const reading_fields = ["readings", ...[2, 3, 4, 5, 6].map(axis => `axis_${axis}_readings`)];
const physical_axis = slot => slot > 0 ? (slot - 1) % reading_fields.length + 1 : 0;
const reading_field = slot => reading_fields[physical_axis(slot) - 1];
const reading_axis = field => reading_fields.indexOf(field) + 1;
const reading_slot = row => Number(row?.measurement_slot) || reading_axis(row?.parentfield);
const group_readings = (doc, slot) => (doc[reading_field(slot)] || []).filter(row => reading_slot(row) === slot);
const assignment_slot = (doc, assignment) => Number(doc.results?.find(result =>
    physical_axis(Number(result.axis_number)) === Number(assignment.axis_number)
    && (!result.physical_axis_no || result.measurement_group_link === assignment.measurement_group_link))?.axis_number);
// Eight decimal places fit within JavaScript safe integers for allowed sizes.
const nominal_key = value => Math.round(Number(value) * 1e8);
const direct_match_tolerance = 100; // 0.000001 in the axis length unit
const has_series = row => [row.series_1, row.series_2, row.series_3].some(value => value != null && value !== "");
const has_reference_or_measurement = row => (row.self_error_length != null && row.self_error_length !== "") || has_series(row);
const has_reading_data = doc => reading_fields.some(field => doc[field]?.some(has_reference_or_measurement))
    || doc.repeatability_readings?.some(row => row.measured_value != null && row.measured_value !== "");
const read_master_method = "osduo_calibration.calibration.doctype.calibration_master.calibration_master.get_axis_readings";
const stack_suggestion_batch_size = 25; // Keep in sync with nominal_sources.py.

frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
        lock_model_tables(frm);
        $(frm.wrapper).on("grid-row-render.calibration-readings", (_event, row) => {
            update_reading_headings(frm, row.grid.df.fieldname);
        });
        frm.set_query("calibrated_by_user", () => ({
            query: "osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate.calibration_engineer_query",
        }));
        frm.set_query("sales_order", () => ({
            filters: { docstatus: 1, ...(frm.doc.customer_instrument ? { customer: frm.doc.customer } : {}) },
        }));
        frm.set_query("customer_instrument", () => ({
            filters: {
                instrument_status: ["!=", "Retired"],
                ...((!frm._applied_instrument || frm.doc.sales_order) && frm.doc.customer
                    ? { customer: frm.doc.customer } : {}),
            },
        }));
        frm.set_query("letter_head", () => ({ filters: { disabled: 0 } }));
        frm.set_query("calibration_master", "results", () => ({
            filters: { next_due_date: [">=", frappe.datetime.get_today()] },
        }));
        frm.set_query("calibration_master", "additional_masters", () => ({
            filters: { next_due_date: [">=", frappe.datetime.get_today()] },
        }));
        frm.set_query("measurement_group_link", "additional_masters", (doc, cdt, cdn) => ({
            filters: { name: ["in", (doc.results || []).filter(row =>
                physical_axis(Number(row.axis_number)) === Number(locals[cdt]?.[cdn]?.axis_number))
                .map(row => row.measurement_group_link).filter(Boolean)] },
        }));
        frm.set_query("device_model", () => frm.doc.device_type
            ? { filters: { device_type: frm.doc.device_type } } : {});
        frm.set_query("address", () => frm.doc.customer ? ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: { link_doctype: "Customer", link_name: frm.doc.customer, disabled: 0 },
        }) : { filters: { name: ["=", ""] } });
        frm.set_query("company_address", () => frm.doc.company ? ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: { link_doctype: "Company", link_name: frm.doc.company, disabled: 0 },
        }) : { filters: { name: ["=", ""] } });
        frm.set_query("sales_invoice", () => ({
            filters: frm.doc.sales_order && frm.doc.company
                ? { customer: frm.doc.customer, company: frm.doc.company, docstatus: 1 }
                : { name: ["=", ""] },
        }));
    },

    async customer_instrument(frm) {
        if (frm.doc.docstatus !== 0 || frm._restoring_instrument || (frm.doc.workflow_state || "Draft") !== "Draft") return;
        const doc = frm.doc;
        const instrument = doc.customer_instrument;
        const applied = frm._applied_instrument;
        if (instrument === applied) return;
        const current = () => frm.doc === doc && doc.customer_instrument === instrument;
        const restore = async () => {
            if (!current()) return;
            frm._restoring_instrument = true;
            try {
                await frm.set_value("customer_instrument", applied || null);
            } finally {
                frm._restoring_instrument = false;
            }
        };
        const has_readings = () => has_reading_data(doc);
        if (!instrument || has_readings()) {
            await restore();
            if (has_readings()) frappe.msgprint(__("Clear the previous readings before changing the Customer Instrument."));
            return;
        }
        let details;
        try {
            ({ message: details } = await frappe.call({
                method: "osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument.certificate_defaults",
                args: { instrument },
            }));
        } catch (error) {
            await restore();
            throw error;
        }
        if (!current() || !details) return;
        if (has_readings()) {
            await restore();
            return frappe.msgprint(__("Clear the previous readings before changing the Customer Instrument."));
        }
        if (doc.sales_order && doc.customer !== details.customer) {
            await restore();
            return frappe.msgprint(__("The Sales Order must belong to the selected Customer Instrument's customer."));
        }
        frm._applying_instrument = true;
        try {
            const address = details.customer_address || (doc.customer === details.customer ? doc.address : null);
            const { customer_address, ...fields } = details;
            await frm.set_value({ ...fields, address });
            frm._applied_instrument = instrument;
        } finally {
            frm._applying_instrument = false;
        }
    },

    async device_model(frm) {
        if (frm.doc.docstatus !== 0 || frm._restoring_device_model || (frm.doc.workflow_state || "Draft") !== "Draft") return;
        const doc = frm.doc;
        const model = doc.device_model;
        const applied = frm._applied_device_setup;
        if (model === applied?.model) return;
        const current = () => frm.doc === doc && doc.device_model === model && doc.docstatus === 0
            && (doc.workflow_state || "Draft") === "Draft";
        const restore = async () => {
            if (!current()) return;
            frm._restoring_device_model = true;
            try {
                await frm.set_value({ device_model: applied?.model || null, device_type: applied?.device_type || doc.device_type });
            } finally {
                frm._restoring_device_model = false;
            }
        };
        if (!model) return restore();
        let setup;
        try {
            ({ message: setup } = await frappe.call({
                method: "osduo_calibration.device_catalog.get_certificate_model_setup",
                args: { model_name: model },
            }));
        } catch (error) {
            await restore();
            throw error;
        }
        if (!current() || !setup) return;
        if (has_reading_data(doc)) {
            const confirmed = await new Promise(resolve => frappe.confirm(
                __("Changing the Model will clear all readings and replace the measurement setup on every axis. Continue?"),
                () => resolve(true), () => resolve(false),
            ));
            if (!confirmed) return restore();
            if (!current()) return;
        }
        const sameType = applied?.device_type === setup.header.device_type;
        const references = {
            calibration_procedure: ["calibration_procedure", "Calibration Procedure"],
            reference_standard: ["device_reference_standard", "Reference Standard"],
        };
        const oldReference = sameType ? doc.results?.[0] : null;
        const referenceValues = {};
        for (const [field, [target, doctype]] of Object.entries(references)) {
            const reference = setup.references[field];
            if (reference) frappe.utils.add_link_title(doctype, reference.name, reference.label);
            referenceValues[target] = oldReference?.[target] || reference?.name || null;
        }
        reading_fields.forEach(field => frm.clear_table(field));
        for (const row of setup.axes) {
            for (const size of setup.nominal_sizes[row.axis_number] || []) {
                frm.add_child(reading_field(row.axis_number), {
                    nominal_mm: size, measurement_slot: row.physical_axis_no ? row.axis_number : 0,
                });
            }
        }
        frm.clear_table("repeatability_readings");
        for (const [axis, positions] of Object.entries(setup.repeatability)) {
            const axis_number = Number(axis);
            const unit = setup.axes.find(row => row.axis_number === axis_number)?.unit_system === "Inches" ? "in" : "mm";
            for (const { nominal_size, count } of positions) {
                for (let sequence = 1; sequence <= count; sequence++) {
                    frm.add_child("repeatability_readings", { axis_number, nominal_size, sequence, unit });
                }
            }
        }
        frm.clear_table("results");
        frm.clear_table("additional_masters");
        for (const axis of setup.axes) {
            frm.add_child("results", { ...axis, ...referenceValues });
        }
        const missingUncertainty = setup.axes.filter(axis => !axis.uncertainty_um).map(axis =>
            `${physical_axis(Number(axis.axis_number))} · ${axis.measurement_group}`);
        if (missingUncertainty.length) {
            frappe.show_alert({
                message: __("Set Expanded Uncertainty on Device Model {0} for axis: {1}.",
                    [model, missingUncertainty.join(", ")]),
                indicator: "orange",
            });
        }
        frm._applied_device_setup = { model, device_type: setup.header.device_type };
        frappe.utils.add_link_title("Calibration Device Model", model, setup.header.instrument_model);
        frappe.utils.add_link_title("Calibration Device Type", setup.header.device_type, setup.header.instrument_type);
        await frm.set_value({ ...setup.header, ...setup.accreditation, model_axes_v2: 1,
            nominal_plan: JSON.stringify(setup.nominal_sizes),
            repeatability_plan: Object.keys(setup.repeatability).length ? JSON.stringify(setup.repeatability) : null });
        ["results", "additional_masters", "repeatability_readings", ...reading_fields]
            .forEach(field => frm.refresh_field(field));
        configure_repeatability_grid(frm);
        reading_fields.forEach(field => update_reading_headings(frm, field));
        configure_master_grid(frm);
        configure_nominal_grids(frm);
        frm.dirty();
    },

    async sales_order(frm) {
        if (frm.doc.docstatus !== 0) return;
        const order = frm.doc.sales_order;
        if (!order) return frm.set_value("sales_invoice", null);
        const { message } = await frappe.db.get_value(
            "Sales Order", order, ["customer", "company", "customer_address", "po_no"],
        );
        if (frm.doc.sales_order !== order || !message?.company) return;
        if (frm.doc.customer_instrument && frm.doc.customer !== message.customer) {
            return frappe.msgprint(__("The Sales Order must belong to the selected Customer Instrument's customer."));
        }
        frm._applying_sales_order = true;
        try {
            await frm.set_value({
                customer: message.customer,
                company: message.company,
                address: (frm.doc.customer_instrument && frm.doc.address) || message.customer_address || null,
                customer_reference: message.po_no || null,
                sales_invoice: null,
            });
        } finally {
            frm._applying_sales_order = false;
        }
    },

    async company(frm) {
        if (frm.doc.docstatus !== 0) return;
        const company = frm.doc.company;
        if (frm._issuer_company !== undefined && frm._issuer_company !== company) {
            await frm.set_value("company_address", null);
        }
        frm._issuer_company = company;
        const { message } = company
            ? await frappe.db.get_value("Company", company, "default_letter_head")
            : {};
        if (frm.doc.company === company) {
            if (!frm.doc.letter_head || frm.doc.letter_head === frm._company_default_letter_head) {
                await frm.set_value("letter_head", message?.default_letter_head || null);
            }
            frm._company_default_letter_head = message?.default_letter_head || null;
        }
    },

    async onload(frm) {
        frm._applied_instrument = frm.doc.customer_instrument;
        frm._applied_device_setup = { model: frm.doc.device_model, device_type: frm.doc.device_type };
        frm._issuer_company = frm.doc.company;
        if (frm.doc.docstatus === 0) await set_due_date_default(frm, true);
        if (!frm.is_new()) return;
        if (frm.doc.amended_from && !frm._osduo_amendment_initialized) {
            frm._osduo_amendment_initialized = true;
            // Frappe can copy fields on Amend despite no_copy.
            await frm.set_value({
                workflow_state: "Draft",
                certificate_number: null,
                authorized_by: null,
                authorized_user: null,
                verification_token: null,
                issuer_name: null,
                issuer_address: null,
                sales_invoice: null,
            });
        }
        if (!frm.doc.calibrated_by_user && frappe.user.has_role("Calibration Engineer")) {
            await frm.set_value("calibrated_by_user", frappe.session.user);
        }
        if (!frm.doc.amended_from && frm.doc.customer_instrument && !frm.doc.results?.length) {
            frm._applied_instrument = null;
            await frm.trigger("customer_instrument");
        } else if (!frm.doc.amended_from && frm.doc.device_model && !frm.doc.results?.length) {
            frm._applied_device_setup.model = null;
            await frm.trigger("device_model");
        }
        if (frm.doc.company && !frm.doc.letter_head) await frm.trigger("company");
    },

    calibration_date(frm) {
        return set_due_date_default(frm);
    },

    customer(frm) {
        if (frm._applying_sales_order || frm._applying_instrument) return;
        return frm.set_value({
            address: null,
            customer_name: null,
            customer_address: null,
            sales_order: null,
            sales_invoice: null,
            customer_reference: null,
        });
    },

    address(frm) {
        frm.set_value("customer_address", null);
    },

    refresh(frm) {
        lock_model_tables(frm);
        configure_repeatability_grid(frm);
        format_readings(frm);
        configure_master_grid(frm);
        configure_nominal_grids(frm);
        const selections = frm._axis_master_selections ||= new WeakMap();
        for (const row of frm.doc.results || []) {
            if (!selections.has(row)) selections.set(row, row.calibration_master || null);
        }
        const canEditIssuedInvoice = frappe.user.has_role("Calibration Manager");
        const invoiceField = frappe.meta.get_docfield(frm.doctype, "sales_invoice");
        frm.set_df_property("sales_invoice", "read_only",
            Number(Boolean(invoiceField?.read_only || (frm.doc.docstatus === 1 && !canEditIssuedInvoice))));
        if (!frm.is_new() && is_draft(frm) && frm.doc.device_model && frm.perm?.[0]?.write && !frm.save_disabled) {
            frm.add_custom_button(__("Save & Refresh Uncertainty"), () => {
                frm.dirty();
                return frm.save();
            });
        }
        if (frm.doc.docstatus !== 1 || !frm.perm?.[0]?.read || !frm.perm?.[0]?.print) return;

        const method = "/api/method/osduo_calibration.api.download_pdf";
        const openPdf = (kind) => {
            const params = new URLSearchParams({ name: frm.doc.name, kind });
            window.open(`${method}?${params}`, "_blank", "noopener");
        };
        frm.add_custom_button(__("Certificate PDF"), () => openPdf("certificate"));
        frm.add_custom_button(__("Sticker PDF"), () => openPdf("sticker"));
    },
});

function lock_model_tables(frm) {
    for (const field of ["results", ...reading_fields]) {
        const grid = frm.get_field(field)?.grid;
        if (!grid) continue;
        grid.cannot_add_rows = true;
        if (field === "results") grid.df.cannot_delete_rows = true;
    }
}

function corrected_repeatability_position(nominal, selfError) {
    // Model positions and saved self-errors are canonical decimal strings.
    // Use scaled integers so small signed corrections do not round away.
    const parts = [nominal, selfError].map(value => /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(String(value ?? "")));
    if (parts.some(part => !part)) return null;
    const scale = Math.max(...parts.map(part => part[3]?.length || 0));
    const total = parts.reduce((sum, [, sign, integer, fraction = ""]) =>
        sum + (sign === "-" ? -1n : 1n) * BigInt(integer + fraction.padEnd(scale, "0")), 0n);
    const digits = (total < 0n ? -total : total).toString().padStart(scale + 1, "0");
    const split = digits.length - scale;
    const fraction = digits.slice(split).replace(/0+$/, "");
    return (total < 0n ? "-" : "") + digits.slice(0, split) + (fraction ? `.${fraction}` : "");
}

function repeatability_preview(values, method, factor) {
    // Use integer units of 1e-8 to preserve small differences at large lengths.
    const readings = values.map(value => {
        const parts = /^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i.exec(String(value ?? "").trim());
        if (!parts || !(parts[2] || parts[3])) return null;
        const scale = 8 - (parts[3] || "").length + Number(parts[4] || 0);
        const digits = BigInt(parts[2] + (parts[3] || ""));
        if (scale < 0 || !Number.isSafeInteger(scale)) return null;
        if (!digits) return 0n;
        if (scale > 14) return null;
        const scaled = digits * 10n ** BigInt(scale);
        return scaled <= 100000000000000n ? (parts[1] === "-" ? -scaled : scaled) : null;
    });
    if (readings.length < 3 || readings.includes(null)) return "";

    const units = BigInt(factor) * 100n; // hundredths of µm or µin
    const lengthScale = 100000000n;
    let cents;
    if (method === "range") {
        const min = readings.reduce((a, b) => a < b ? a : b);
        const max = readings.reduce((a, b) => a > b ? a : b);
        cents = ((max - min) * units + lengthScale / 2n) / lengthScale;
    } else {
        const n = BigInt(readings.length);
        const sum = readings.reduce((a, b) => a + b, 0n);
        const squares = readings.reduce((a, b) => a + b * b, 0n);
        // (2s)^2 in squared centi-units. Compare the exact fraction to the
        // halfway point before rounding, like the PDF's Decimal calculation.
        const numerator = 4n * units ** 2n * (n * squares - sum ** 2n);
        const denominator = lengthScale ** 2n * n * (n - 1n);
        let low = 0n;
        let high = 10n ** BigInt(Math.ceil((numerator / denominator).toString().length / 2));
        while (high - low > 1n) {
            const middle = (low + high) / 2n;
            if (middle ** 2n * denominator <= numerator) low = middle;
            else high = middle;
        }
        cents = low + (4n * numerator >= (2n * low + 1n) ** 2n * denominator ? 1n : 0n);
    }
    return `${cents / 100n}.${String(cents % 100n).padStart(2, "0")}`;
}

const repeatability_key = (axis, nominal, sequence) => `${axis}:${nominal_key(nominal)}:${sequence}`;

function repeatability_grid_data(frm, excludedRow) {
    const points = new Map();
    const slots = new Map((frm.doc.repeatability_readings || []).filter(row => row !== excludedRow)
        .map(row => [repeatability_key(row.axis_number, row.nominal_size, row.sequence), row]));
    let missing = null;
    for (const [axis, positions] of Object.entries(JSON.parse(frm.doc.repeatability_plan || "{}"))) {
        const axis_number = Number(axis);
        const setup = axis_setup(frm, axis_number);
        const unit = setup?.unit_system === "Inches" ? "in" : "mm";
        const errorUnit = unit === "in" ? "µin" : "µm";
        const corrections = new Map(group_readings(frm.doc, axis_number)
            .map(row => [nominal_key(row.nominal_mm), row.self_error_length]));
        for (const { nominal_size, count, method, rmpe } of positions) {
            const values = [];
            for (let sequence = 1; sequence <= count; sequence++) {
                const row = slots.get(repeatability_key(axis, nominal_size, sequence));
                if (!row && !missing) missing = { axis_number, nominal_size, sequence, unit };
                values.push(row?.measured_value);
            }
            const position = is_squareness(setup) ? nominal_size : corrected_repeatability_position(
                nominal_size, corrections.get(nominal_key(nominal_size)),
            );
            const value = repeatability_preview(values, method, error_unit_factor(setup));
            const label = method === "range" ? __("Range") : __("R (2s)");
            points.set(repeatability_key(axis, nominal_size, 0), {
                position: position ?? __("Awaiting Master"), count,
                repeatability_result_display: value && `${label}: ${value} ${errorUnit}`,
                rmpe_limit_display: `${rmpe} ${errorUnit}`,
            });
        }
    }
    return { points, missing };
}

function update_repeatability_grid(frm) {
    const grid = frm.get_field("repeatability_readings")?.grid;
    if (!grid) return;
    const { points, missing } = repeatability_grid_data(frm);
    frm._repeatability_points = points;
    grid.cannot_add_rows = !is_draft(frm) || !missing;
    if (grid.wrapper && grid.grid_pagination) grid.setup_toolbar();
    for (const row of grid.grid_rows || []) {
        if (!row?.doc) continue;
        for (const field of ["axis_number", "study_group", "nominal_size", "repeatability_result_display", "rmpe_limit_display"]) {
            row.refresh_field(field);
        }
    }
}

function configure_repeatability_grid(frm) {
    const field = "repeatability_readings";
    const grid = frm.get_field(field)?.grid;
    if (!grid) return;
    set_grid_formatter(frm, field, "axis_number", value => String(physical_axis(Number(value)) || ""));
    set_grid_formatter(frm, field, "study_group", (_value, _df, _options, row) => {
        const setup = axis_setup(frm, Number(row?.axis_number));
        return frappe.utils.escape_html(setup?.measurement_group || "");
    });
    for (const column of ["nominal_size", "repeatability_result_display", "rmpe_limit_display"]) {
        set_grid_formatter(frm, field, column, (value, _df, _options, row) => {
            const point = row && frm._repeatability_points?.get(repeatability_key(row.axis_number, row.nominal_size, 0));
            const text = column === "nominal_size" ? point?.position ?? value
                : point && Number(row.sequence) === point.count ? point[column] : "";
            return frappe.utils.escape_html(String(text ?? ""));
        });
    }
    update_repeatability_grid(frm);
}

frappe.ui.form.on("Calibration Repeatability Reading", {
    repeatability_readings_add(frm, cdt, cdn) {
        const row = locals[cdt]?.[cdn];
        if (!row) return;
        const { missing } = repeatability_grid_data(frm, row);
        if (!is_draft(frm) || !missing) {
            frappe.model.clear_doc(cdt, cdn);
            frm.refresh_field("repeatability_readings");
        } else {
            Object.assign(row, missing, { measured_value: null });
        }
        configure_repeatability_grid(frm);
    },
    repeatability_readings_remove: update_repeatability_grid,
    repeatability_readings_delete: update_repeatability_grid,
    measured_value: update_repeatability_grid,
});

function configure_master_grid(frm) {
    const masters = frm.get_field("additional_masters")?.grid;
    if (!masters) return;
    const canAdd = is_draft(frm)
        && !!frm.doc.results?.some(row => !!reading_field(Number(row.axis_number)));
    masters.cannot_add_rows = !canAdd;
    frm.refresh_field("additional_masters");
}

function is_draft(frm) {
    return frm.doc.docstatus === 0 && (frm.doc.workflow_state || "Draft") === "Draft";
}

function configure_nominal_grids(frm) {
    for (const field of reading_fields) {
        const grid = frm.get_field(field)?.grid;
        if (!grid) continue;
        const axis = reading_axis(field);
        const setups = (frm.doc.results || []).filter(row => physical_axis(Number(row.axis_number)) === axis);
        const enabled = is_draft(frm) && frm.doc.nominal_plan && setups.length && grid.is_editable();
        const buttons = [
            [__("Load Exact Matches"), false], [__("Choose Master Readings"), true], [__("Resolve Missing Sizes"), "bulk"],
        ];
        for (const [label, choose] of buttons) {
            const eligible = setups.filter(setup => choose !== "bulk" || !is_squareness(setup));
            if (enabled && eligible.length) {
                grid.add_custom_button(label, () => {
                    if (eligible.length === 1) return load_nominal_axis(frm, Number(eligible[0].axis_number), choose);
                    frappe.prompt([{
                        fieldname: "group", fieldtype: "Select", label: __("Measurement Group"), reqd: 1,
                        options: eligible.map(setup => setup.measurement_group),
                    }], ({ group }) => {
                        const setup = eligible.find(row => row.measurement_group === group);
                        if (setup) return load_nominal_axis(frm, Number(setup.axis_number), choose);
                    }, label);
                });
            } else {
                grid.custom_buttons?.[label]?.addClass("hidden");
            }
        }
    }
}

async function load_nominal_axis(frm, axis, choose) {
    const doc = frm.doc;
    const field = reading_field(axis);
    const setup = axis_setup(frm, axis);
    if (!setup || !field || !is_draft(frm) || !doc.nominal_plan) return;
    const plan = doc.nominal_plan;
    const sizes = JSON.parse(plan)[axis] || [];
    if (!sizes.length) return frappe.msgprint(__("Set Nominal Sizes on the Device Model for Axis {0}.", [axis]));
    const assigned_names = () => [...new Set([setup.calibration_master, ...(doc.additional_masters || [])
        .filter(row => assignment_slot(doc, row) === axis).map(row => row.calibration_master)].filter(Boolean))];
    const names = assigned_names();
    const current = () => frm.doc === doc && is_draft(frm) && doc.nominal_plan === plan
        && axis_setup(frm, axis) === setup && JSON.stringify(assigned_names()) === JSON.stringify(names);
    if (!names.length) return frappe.msgprint(__("Assign at least one Calibration Master to this axis."));
    const masters = await Promise.all(names.map(master_name => frappe.xcall(read_master_method,
        { master_name, unit_system: setup.unit_system || "Metric" })));
    if (!current()) return;
    const candidates = masters.flatMap(master => master.readings.map(row => ({
        row, serial: master.serial_number,
        source: [row.source_calibration_master, row.nominal_mm, master.certificate_number, master.calibration_date],
    })));
    const reading_for = size => group_readings(doc, axis).find(row => Number(row.nominal_mm) === Number(size));
    const refresh = () => {
        frm.refresh_field(field);
        update_repeatability_grid(frm);
        frm.dirty();
    };
    if (choose === "bulk") {
        if (is_squareness(setup)) return;
        return review_missing_sizes(frm, axis, field, setup, sizes, candidates, reading_for, current, refresh);
    }
    if (!choose) {
        const by_size = new Map();
        for (const candidate of candidates) {
            const size = nominal_key(candidate.row.nominal_mm);
            if (!by_size.has(size)) by_size.set(size, candidate);
        }
        const known = [...by_size.keys()].sort((a, b) => a - b);
        const find_match = size => {
            let low = 0, high = known.length;
            while (low < high) {
                const mid = Math.floor((low + high) / 2);
                if (known[mid] < size) low = mid + 1;
                else high = mid;
            }
            const nearest = [known[low], known[low - 1]]
                .filter(candidate => Math.abs(candidate - size) <= direct_match_tolerance)
                .sort((a, b) => Math.abs(a - size) - Math.abs(b - size))[0];
            return by_size.get(nearest);
        };
        const rows = new Map(group_readings(doc, axis).map(row => [nominal_key(row.nominal_mm), row]));
        let changed = false;
        for (const size of sizes) {
            const nominal = nominal_key(size);
            const match = find_match(nominal);
            const existing = rows.get(nominal);
            if (existing?.master_components) continue;
            if (!match && existing) continue;
            const values = match
                ? { ...match.row, nominal_mm: size, master_components: JSON.stringify([match.source]) }
                : { nominal_mm: size };
            if (existing) await frappe.model.set_value(existing.doctype, existing.name, values);
            else frm.add_child(field, { ...values, measurement_slot: setup.physical_axis_no ? axis : 0 });
            changed = true;
            if (!current()) return;
        }
        if (changed) refresh();
        const missing = group_readings(doc, axis).filter(row => !row.master_components).length;
        if (missing) frappe.show_alert({ message: __("{0} nominal sizes still need a master selection on Axis {1}.",
            [missing, `${physical_axis(axis)} · ${setup.measurement_group}`]), indicator: "orange" });
        return;
    }
    async function choose_sources(size) {
        const row = reading_for(size);
        const chosen = JSON.parse(row?.master_components || "[]");
        const squareness = is_squareness(setup);
        const eligible = candidates.filter(item => {
            const difference = nominal_key(item.row.nominal_mm) - nominal_key(size);
            return (squareness ? Math.abs(difference) : difference) <= direct_match_tolerance;
        });
        if (!eligible.length) return frappe.msgprint(__("No assigned Master has a matching reading or usable component."));
        const suggestions = squareness ? [] : await frappe.xcall("osduo_calibration.nominal_sources.suggest_nominal_stacks",
            { nominal: size, sizes: JSON.stringify(eligible.map(item => item.source[1])) });
        if (!current() || reading_for(size) !== row) return;
        const unit = setup.unit_system === "Inches" ? "in" : "mm";
        const fields = [{
            fieldname: "components", fieldtype: "MultiCheck", label: __("Master Readings"), columns: 2,
            sort_options: false,
            options: eligible.map((candidate, index) => ({
                label: frappe.utils.escape_html(candidate_label(candidate, unit)),
                value: String(index),
                checked: chosen.some(([name, nominal]) => name === candidate.source[0]
                    && nominal_key(nominal) === nominal_key(candidate.source[1])),
            })),
            description: squareness ? __("Select one master reading at this height.")
                : __("Select one exact match or multiple physical sizes that add up to this nominal size."),
        }];
        if (suggestions.length) {
            fields.unshift({
                fieldname: "suggestion", fieldtype: "Select", label: __("Suggested Valid Stacks"),
                options: ["", ...suggestions.map((stack, i) => ({ value: String(i), label: stack_label(stack, eligible, unit) }))],
                onchange() {
                    const stack = suggestions[this.get_value()];
                    if (!stack) return;
                    const checks = dialog.fields_dict.components;
                    checks.selected_options = stack.map(String);
                    checks.select_options(checks.selected_options);
                },
            });
        }
        const dialog = new frappe.ui.Dialog({
            title: __("Select Master Readings for {0}", [size]),
            fields,
            primary_action_label: __("Use Selection"),
            async primary_action({ components }) {
                if (!current() || reading_for(size) !== row) return dialog.hide();
                if (!components?.length || (squareness && components.length !== 1)) {
                    return frappe.msgprint(__("Select a valid set of master readings."));
                }
                const entries = [...components].sort((a, b) => Number(a) - Number(b)).map(index => eligible[index].source);
                const sources = JSON.stringify(entries);
                if (row && JSON.stringify(chosen) !== sources && has_series(row)) {
                    return frappe.msgprint(__("Clear the measured series before changing the master sources for this reading."));
                }
                const reference = await frappe.xcall("osduo_calibration.nominal_sources.preview_nominal_source",
                    { nominal: size, sources, unit_system: setup.unit_system || "Metric" });
                if (!current() || reading_for(size) !== row) return dialog.hide();
                const values = { ...reference, master_components: sources };
                if (row) await frappe.model.set_value(row.doctype, row.name, values);
                else frm.add_child(field, { ...values, measurement_slot: setup.physical_axis_no ? axis : 0 });
                refresh();
                dialog.hide();
            },
        });
        dialog.show();
    }
    if (typeof choose === "string") return choose_sources(choose);
    const size_dialog = new frappe.ui.Dialog({
        title: __("Choose Nominal Size for Axis {0} · {1}", [physical_axis(axis), setup.measurement_group]),
        fields: [{ fieldname: "size", fieldtype: "Select", label: __("Nominal Size"), reqd: 1,
            options: sizes, default: sizes.find(size => !reading_for(size)?.master_components) || sizes[0] }],
        primary_action_label: __("Choose Sources"),
        primary_action({ size }) {
            size_dialog.hide();
            if (current()) return choose_sources(size);
        },
    });
    size_dialog.show();
}

function candidate_label({ source: [name, nominal], serial }, unit) {
    return `${name} - (${serial || __("No serial number")}) - ${nominal} ${unit}`;
}

function stack_label(stack, candidates, unit) {
    return frappe.utils.escape_html(stack.map(index => candidate_label(candidates[index], unit)).join(" + "));
}

async function review_missing_sizes(frm, axis, field, setup, sizes, candidates, reading_for, current, refresh) {
    const missing = sizes.map(size => ({ size, row: reading_for(size) })).filter(item => !item.row?.master_components);
    if (!missing.length) return frappe.msgprint(__("All nominal sizes in this measurement group already have a Master source."));
    const candidate_sizes = JSON.stringify(candidates.map(item => item.source[1]));
    const suggestions = [];
    for (let start = 0; start < missing.length; start += stack_suggestion_batch_size) {
        const batch = missing.slice(start, start + stack_suggestion_batch_size);
        suggestions.push(...await frappe.xcall("osduo_calibration.nominal_sources.suggest_nominal_stacks_batch", {
            nominals: JSON.stringify(batch.map(item => item.size)), sizes: candidate_sizes,
        }));
        if (!current()) return;
    }
    const unit_system = setup.unit_system || "Metric";
    const unit = unit_system === "Inches" ? "in" : "mm";
    const dialog = new frappe.ui.Dialog({
        title: __("Resolve Missing Sizes for Axis {0} · {1}", [physical_axis(axis), setup.measurement_group]),
        size: "large",
        fields: [{
            fieldtype: "HTML", fieldname: "instructions",
            options: `<p>${__("Review the suggestions and choose only the stacks actually used. Blank selections leave those rows unchanged.")}</p>`,
        }, ...missing.map(({ size }, index) => {
            const stacks = suggestions[index];
            return {
                fieldname: `size_${index}`, fieldtype: "Select", label: `${size} ${unit}`,
                options: ["", ...stacks.map((stack, i) => ({
                    value: String(i), label: stack_label(stack, candidates, unit),
                }))],
                default: stacks.length === 1 ? "0" : "",
                read_only: Number(!stacks.length),
                description: stacks.length ? "" : __("No suggested stack. Use Select Combination to choose blocks manually."),
            };
        })],
        primary_action_label: __("Apply Selected Stacks"),
        async primary_action(values) {
            const selected = missing.flatMap((item, i) => {
                const stack = suggestions[i][values[`size_${i}`]];
                return stack ? [{ ...item, sources: JSON.stringify(stack.map(index => candidates[index].source)) }] : [];
            });
            if (!selected.length) return frappe.msgprint(__("Choose at least one stack to apply."));
            const unchanged = () => current() && selected.every(({ row, size }) =>
                reading_for(size) === row && !row?.master_components);
            const retry = () => {
                dialog.hide();
                frappe.msgprint(__("The Master assignments or readings changed. Reopen Resolve Missing Sizes."));
            };
            if (!unchanged()) return retry();
            const references = await frappe.xcall("osduo_calibration.nominal_sources.preview_nominal_sources", {
                selections: JSON.stringify(selected.map(({ size, sources }) => [size, sources])), unit_system,
            });
            if (!unchanged()) return retry();
            await Promise.all(selected.map(({ row, sources }, i) => {
                const values = { ...references[i], master_components: sources };
                if (row) return frappe.model.set_value(row.doctype, row.name, values);
                return frm.add_child(field, { ...values, measurement_slot: setup.physical_axis_no ? axis : 0 });
            }));
            refresh();
            dialog.hide();
        },
    });
    dialog.show();
}

function set_due_date_default(frm, initializing = false) {
    const calibration = frm.doc.calibration_date;
    if (!calibration || frm.doc.docstatus !== 0) return;
    const previous = frm._osduo_default_due_date;
    const anniversary = frappe.datetime.add_months(calibration, 12);
    const suggested = frappe.datetime.add_days(anniversary, -1).slice(0, 10);
    frm._osduo_default_due_date = suggested;
    if (!frm.doc.due_date || (!initializing && frm.doc.due_date === previous)) {
        return frm.set_value("due_date", suggested);
    }
}

frappe.ui.form.on("Calibration Result", {
    async calibration_master(frm, cdt, cdn) {
        const setup = locals[cdt]?.[cdn];
        const axis = Number(setup?.axis_number);
        const masterName = setup?.calibration_master || null;
        const isDraft = () => frm.doc.docstatus === 0 && (frm.doc.workflow_state || "Draft") === "Draft";
        if (!setup || !isDraft()) return;
        if (!reading_field(axis) || physical_axis(axis) > frm.doc.measuring_axes || axis_setup(frm, axis) !== setup) {
            return frappe.msgprint(__("Select a valid axis number before loading master readings."));
        }
        const selections = frm._axis_master_selections ||= new WeakMap();
        const previous = selections.get(setup) || null;
        // Reverting a selection also triggers this form event.
        if (masterName === previous) return;
        if (masterName && (frm.doc.additional_masters || []).some(row =>
            assignment_slot(frm.doc, row) === axis && row.calibration_master === masterName)) {
            await frappe.model.set_value(cdt, cdn, "calibration_master", previous);
            return frappe.msgprint(__("Select each Calibration Master only once per axis."));
        }
        const field = reading_field(axis);
        if (frm.doc.nominal_plan) {
            const in_use = previous && group_readings(frm.doc, axis).some(row =>
                JSON.parse(row.master_components || "[]").some(entry => entry[0] === previous));
            if (in_use) {
                await frappe.model.set_value(cdt, cdn, "calibration_master", previous);
                return frappe.msgprint(__("Clear the readings that use this Master before changing it."));
            }
            selections.set(setup, masterName);
            if (masterName) return load_nominal_axis(frm, axis, false);
            return;
        }
        const primaryReadings = () => (frm.doc[field] || []).filter(row =>
            !row.source_calibration_master || row.source_calibration_master === previous);
        const hasReadings = () => Boolean(primaryReadings().length);
        const keepExisting = async () => {
            if (previous || primaryReadings().some(row => row.source_calibration_master)) {
                await frappe.model.set_value(cdt, cdn, "calibration_master", previous);
                return frappe.msgprint(__("Clear the readings for Axis {0} before changing its Calibration Master.", [axis]));
            }
            selections.set(setup, masterName);
            frappe.show_alert({ message: __("Existing readings for Axis {0} were kept.", [axis]), indicator: "orange" });
        };
        if (hasReadings()) return keepExisting();
        if (!masterName) {
            selections.set(setup, null);
            return frappe.model.set_value(cdt, cdn, { loaded_master_cert_no: null, loaded_master_cal_date: null });
        }
        const doc = frm.doc;
        const requests = frm._axis_master_requests ||= new WeakMap();
        const token = {};
        requests.set(setup, token);
        const current = () => frm.doc === doc && isDraft() && axis <= doc.measuring_axes
            && axis_setup(frm, axis) === setup && setup.calibration_master === masterName
            && requests.get(setup) === token;
        let master;
        try {
            ({ message: master } = await frappe.call({
                method: read_master_method,
                args: { master_name: masterName, unit_system: setup.unit_system || "Metric", include_legacy: true },
            }));
        } catch (error) {
            if (current()) await frappe.model.set_value(cdt, cdn, "calibration_master", previous);
            throw error;
        }
        if (!current() || !master) return;
        if (hasReadings()) return keepExisting();
        selections.set(setup, masterName);
        if (!master.readings.length) {
            await frappe.model.set_value(cdt, cdn, { loaded_master_cert_no: null, loaded_master_cal_date: null });
            return frappe.show_alert({ message: __("This Calibration Master has no saved readings to load."), indicator: "orange" });
        }
        for (const row of master.readings) {
            frm.add_child(field, row);
        }
        await frappe.model.set_value(cdt, cdn, {
            loaded_master_cert_no: master.certificate_number,
            loaded_master_cal_date: master.calibration_date,
        });
        frm.refresh_field(field);
        frm.dirty();
    },
});

frappe.ui.form.on("Calibration Axis Master", {
    async load_readings(frm, cdt, cdn) {
        const doc = frm.doc;
        const assignment = locals[cdt]?.[cdn];
        const axis = assignment && assignment_slot(doc, assignment);
        const setup = axis_setup(frm, axis);
        const masterName = assignment?.calibration_master;
        const draft = () => doc.docstatus === 0 && (doc.workflow_state || "Draft") === "Draft";
        if (!assignment || !draft()) return;
        if (!setup || !masterName) return frappe.msgprint(__("Select a configured Axis No., Measurement Group if required, and Calibration Master."));
        const duplicate = () => setup.calibration_master === masterName || doc.additional_masters.some(row =>
            row !== assignment && assignment_slot(doc, row) === axis && row.calibration_master === masterName);
        if (duplicate()) return frappe.msgprint(__("Select each Calibration Master only once per axis."));
        if (doc.nominal_plan) return load_nominal_axis(frm, axis, false);
        const field = reading_field(axis);
        const loaded = () => (doc[field] || []).some(row => row.source_calibration_master === masterName);
        if (loaded()) return frappe.msgprint(__("Clear this Master's readings on Axis {0} before reloading them.", [axis]));
        const requests = frm._extra_master_requests ||= new WeakMap();
        const token = {};
        requests.set(assignment, token);
        const { message: master } = await frappe.call({
            method: read_master_method,
            args: { master_name: masterName, unit_system: setup.unit_system || "Metric", include_legacy: true },
        });
        if (frm.doc !== doc || !draft() || !doc.additional_masters.includes(assignment)
            || axis_setup(frm, axis) !== setup || assignment_slot(doc, assignment) !== axis
            || assignment.calibration_master !== masterName || requests.get(assignment) !== token
            || loaded() || duplicate() || !master) return;
        if (!master.readings.length) return frappe.msgprint(__("This Calibration Master has no saved readings to load."));
        for (const row of master.readings) frm.add_child(field, row);
        await frappe.model.set_value(cdt, cdn, {
            loaded_master_cert_no: master.certificate_number,
            loaded_master_cal_date: master.calibration_date,
        });
        frm.refresh_field(field);
        frm.dirty();
    },
});

frappe.ui.form.on("Calibration Reading", {
    async clear_row_master(frm, cdt, cdn) {
        const row = locals[cdt]?.[cdn];
        if (!is_draft(frm) || !frm.doc.nominal_plan || !reading_axis(row?.parentfield) || !row.master_components) return;
        if (has_series(row)) {
            return frappe.msgprint(__("Clear the measured series before clearing the Master selection for this reading."));
        }
        await frappe.model.set_value(cdt, cdn, {
            master_components: null, self_error_length: null, combination: null, source_calibration_master: null,
        });
        frm.dirty();
        frm.refresh_field(row.parentfield);
        update_repeatability_grid(frm);
    },
    select_combination(frm, cdt, cdn) {
        const row = locals[cdt]?.[cdn];
        if (row?.nominal_mm) return load_nominal_axis(frm, reading_slot(row), String(row.nominal_mm));
    },
    form_render(frm, cdt, cdn) {
        const row = locals[cdt]?.[cdn];
        const gridRow = row && frm.get_field(row.parentfield)?.grid?.grid_rows_by_docname?.[cdn];
        const fields = gridRow?.grid_form?.fields_dict;
        if (!fields) return;
        const { positionLabel, seriesLabel } = reading_headings(frm, row.parentfield, reading_slot(row));
        fields.nominal_mm?.set_label(positionLabel);
        fields.series_1?.set_label(seriesLabel);
    },
    nominal_mm: preview_reading,
    self_error_length: preview_reading,
    series_1: preview_reading,
    series_2: preview_reading,
    series_3: preview_reading,
    ...Object.fromEntries(reading_fields.map(field => [`${field}_remove`, frm => {
        update_repeatability_grid(frm);
        return Promise.all((frm.doc.results || []).filter(row => reading_field(Number(row.axis_number)) === field)
            .map(row => preview_axis_summary(frm, Number(row.axis_number))));
    }])),
});

function preview_reading(frm, cdt, cdn) {
    const row = locals[cdt]?.[cdn];
    if (!row || frm.doc.docstatus !== 0) return;
    const axis = reading_slot(row);
    return Promise.all([update_reading_preview(frm, row, axis), preview_axis_summary(frm, axis)]);
}

function axis_setup(frm, axis) {
    return (frm.doc.results || []).find(result => Number(result.axis_number) === axis);
}

function error_unit_factor(setup) {
    return setup?.unit_system === "Inches" ? 1000000 : 1000;
}

function is_squareness(setup) {
    return setup?.calculation_method ? setup.calculation_method === "Squareness"
        : setup?.measurement_group === "Frontal Squareness";
}

function uses_length_series(doc) {
    return Number(doc.squareness_length_input) === 1 || !!(doc.__islocal && !doc.amended_from);
}

function reading_headings(frm, field, slot) {
    const physical = reading_axis(field);
    if (!slot && (frm.doc.results || []).filter(row => physical_axis(Number(row.axis_number)) === physical).length > 1) {
        return { positionLabel: __("Nominal Size / Height"), seriesLabel: __("Series 1"),
            note: __("Use the unit shown for each Measurement Group. For Squareness, enter Series 1 only.") };
    }
    const setup = axis_setup(frm, slot || physical);
    const squareness = is_squareness(setup);
    const inches = setup?.unit_system === "Inches";
    const lengthUnit = inches ? "in" : "mm";
    const seriesUnit = squareness && !uses_length_series(frm.doc) ? (inches ? "µin" : "µm") : lengthUnit;
    return {
        positionLabel: squareness ? __("Height") : __("Nominal Size"),
        seriesLabel: `${__("Series 1")} (${seriesUnit})`,
        note: squareness ? __("Nominal squareness is zero at every height. Use Series 1 only.") : "",
    };
}

function update_reading_headings(frm, field) {
    if (!reading_axis(field)) return;
    const grid = frm.get_field(field)?.grid;
    if (!grid?.wrapper) return;
    const { positionLabel, seriesLabel, note } = reading_headings(frm, field);
    // Both grids use the same child DocType. Keep these labels local to
    // the actual table instead of editing shared DocField metadata.
    const header = grid.header_row?.wrapper;
    if (header) {
        header.find('[data-fieldname="nominal_mm"]').attr("title", positionLabel).find(".static-area").text(positionLabel);
        header.find('[data-fieldname="series_1"]').attr("title", seriesLabel).find(".static-area").text(seriesLabel);
    }
    grid.wrapper.find(".grid-description").text(note).toggle(Boolean(note));
}

function reading_preview(row, setup, squarenessLengthInput) {
    const numeric = (value, places = 8) => {
        const text = String(value ?? "").trim();
        const parts = /^[+-]?(?:\d+(?:\.(\d*))?|\.(\d+))(?:e([+-]?\d+))?$/i.exec(text);
        if (!parts) return null;
        const number = Number(text);
        const scale = (parts[1] ?? parts[2] ?? "").length - Number(parts[3] ?? 0);
        return Number.isFinite(number) && Math.abs(number) <= 1000000 && scale <= places ? number : null;
    };
    const nominal = numeric(row.nominal_mm);
    const correction = numeric(row.self_error_length, 14);
    const inputs = [row.series_1, row.series_2, row.series_3];
    const values = inputs.map(value => numeric(value));
    const first = values[0];
    let avg = null;
    let deviation = null;
    if (setup?.measurement_group && nominal != null && nominal >= 0 && correction != null && first != null) {
        if (is_squareness(setup)) {
            if ((row.series_2 ?? "") === "" && (row.series_3 ?? "") === "") {
                if (squarenessLengthInput) {
                    avg = first;
                    deviation = first - correction;
                } else {
                    deviation = first / error_unit_factor(setup) - correction;
                }
            }
        } else if (!inputs.some((input, index) => String(input ?? "").trim() && values[index] == null)) {
            const measured = values.filter(value => value != null);
            avg = measured.reduce((total, value) => total + value, 0) / measured.length;
            deviation = avg - nominal - correction;
        }
    }
    return {
        average_mm: avg,
        deviation_length: deviation,
        deviation_um: deviation == null ? null : deviation * error_unit_factor(setup),
    };
}

function update_reading_preview(frm, row, axis) {
    // Desk previews immediately; the server recalculates with Decimal on save.
    return frappe.model.set_value(row.doctype, row.name,
        reading_preview(row, axis_setup(frm, axis), uses_length_series(frm.doc)));
}

function preview_axis_summary(frm, axis) {
    const setup = axis_setup(frm, axis);
    if (!setup || frm.doc.docstatus !== 0) return;
    const rows = group_readings(frm.doc, axis);
    const deviations = rows.map(row => reading_preview(row, setup, uses_length_series(frm.doc)).deviation_length)
        .filter(value => value != null)
        .map(value => value * error_unit_factor(setup));
    const scale = 10 ** error_precision(setup);
    const round = value => Math.sign(value) * Math.round(Math.abs(value) * scale + 1e-8) / scale;
    const min = deviations.length ? round(deviations.reduce((a, b) => Math.min(a, b))) : null;
    const max = deviations.length ? round(deviations.reduce((a, b) => Math.max(a, b))) : null;
    return frappe.model.set_value(setup.doctype, setup.name, {
        minimum_um: min,
        maximum_um: max,
        span_um: deviations.length ? round(Math.abs(max - min)) : null,
    });
}

function report_precision(result) {
    return result?.unit_system === "Inches" ? 5 : 4;
}

function error_precision(result) {
    return result?.unit_system === "Inches" ? 3 : 2;
}

const deviation_display = new Intl.NumberFormat("en-US", {
    useGrouping: false,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

function format_deviation(value) {
    // Match the PDF's Decimal half-up rounding at ties; toFixed rounds the
    // underlying binary float instead (for example, 1.005 becomes 1.00).
    const text = deviation_display.format(Number(value));
    return text === "-0.00" ? "0.00" : text;
}

function set_grid_formatter(frm, field, column, formatter) {
    const grid = frm.get_field(field)?.grid;
    const df = grid?.get_docfield(column);
    if (!df) return;
    df.formatter = formatter;
    // User-selected columns and child rows can each have their own DocField copies.
    const selected = grid.user_defined_columns?.find(field => field.fieldname === column);
    if (selected) selected.formatter = formatter;
    for (const row of frm.doc[field] || []) {
        const rowField = frappe.meta.get_docfields(row.doctype, row.name, null, grid.docfields)
            .find(field => field.fieldname === column);
        if (rowField) rowField.formatter = formatter;
        const control = grid.grid_rows_by_docname?.[row.name]?.grid_form?.fields_dict?.[column];
        if (control) control.df.formatter = formatter;
    }
}

function study_group_label(setup) {
    return `${setup.measurement_group} (${setup.unit_system === "Inches" ? "in" : "mm"})`;
}

function format_readings(frm) {
    const current = frm.doc.docstatus === 0 || frm.doc.report_precision_v2;
    const errorDisplayV2 = frm.doc.docstatus === 0 || frm.doc.error_display_precision_v2;
    for (const field of [...reading_fields, "results"]) {
        const grid = frm.get_field(field)?.grid;
        const isResult = field === "results";
        if (!grid) continue;
        const setFormatter = (column, formatter) => set_grid_formatter(frm, field, column, formatter);
        if (!isResult) {
            const getResult = row => axis_setup(frm, reading_slot(row) || reading_axis(field))
                || (frm.doc.results || []).find(result => result.measurement_group === row?.measurement_group);
            setFormatter("study_group", (_value, _df, _options, row) => {
                const setup = getResult(row);
                return frappe.utils.escape_html(setup ? study_group_label(setup) : "");
            });
            const isNumber = value => value != null && String(value).trim() && Number.isFinite(Number(value));
            const microunit = setup => setup?.unit_system === "Inches" ? "µin" : "µm";
            setFormatter("nominal_mm", (value, _df, _opts, row) => {
                if (!isNumber(value)) return "";
                const setup = getResult(row);
                return Number(value).toFixed(report_precision(setup));
            });
            setFormatter("self_error_length", (value, _df, _opts, row) => {
                const setup = getResult(row);
                const error = isNumber(value) ? Number(value) * error_unit_factor(setup) : row?.self_error_um;
                return isNumber(error) ? `${Number(error).toFixed(2)} ${microunit(setup)}` : "";
            });
            setFormatter("deviation_length", (value, _df, _opts, row) => {
                const setup = getResult(row);
                const error = isNumber(row?.deviation_um) ? row.deviation_um
                    : isNumber(value) ? Number(value) * error_unit_factor(setup) : null;
                return error == null ? "" : `${format_deviation(error)} ${microunit(setup)}`;
            });
        } else setFormatter("axis_number", value => String(physical_axis(Number(value)) || ""));
        const columns = isResult ? ["minimum_um", "maximum_um", "span_um"] : ["average_mm"];
        for (const column of columns) {
            setFormatter(column, (value, df, options, row) => {
                const axisNo = reading_slot(row) || reading_axis(field);
                const result = isResult ? row : axis_setup(frm, axisNo);
                if (column === "average_mm" && is_squareness(result) && !uses_length_series(frm.doc)) return "";
                const precision = isResult
                    ? (errorDisplayV2 ? 2 : frm.doc.metrology_precision ? error_precision(result)
                        : current ? report_precision(result) : 2)
                    : current ? report_precision(result)
                        : result?.unit_system === "Inches" ? 6 : (frm.doc.signed_deviation ? 4 : 3);
                if (isResult) {
                    if (value == null || value === "" || !Number.isFinite(Number(value))) return "";
                    const shown = errorDisplayV2 ? format_deviation(value) : Number(value).toFixed(precision);
                    return `${shown} ${result?.unit_system === "Inches" ? "µin" : "µm"}`;
                }
                return frappe.form.formatters.Float(value, { ...df, precision },
                    { ...options, always_show_decimals: true }, row);
            });
        }
        frm.refresh_field(field);
        update_reading_headings(frm, field);
    }
}
