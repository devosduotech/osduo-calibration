frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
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
        for (const field of ["calibration_procedure", "reference_standard"]) {
            frm.set_query(field, () => {
                const options = frm._device_references;
                const matches = options && options.device === frm.doc.device_type ? (options.choices[field] || []) : [];
                return { filters: { name: matches.length ? ["in", matches.map(row => row.name)] : ["=", ""] } };
            });
        }
        frm.set_query("calibration_master", "results", () => ({
            filters: { next_due_date: [">=", frappe.datetime.get_today()] },
        }));
        frm.set_query("device_model", () => frm.doc.device_type
            ? { filters: { device_type: frm.doc.device_type } } : {});
        frm.set_query("address", () => frm.doc.customer ? ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: { link_doctype: "Customer", link_name: frm.doc.customer, disabled: 0 },
        }) : { filters: { name: ["=", ""] } });
        frm.set_query("sales_invoice", () => ({
            filters: frm.doc.sales_order && frm.doc.company
                ? { customer: frm.doc.customer, company: frm.doc.company, docstatus: 1 }
                : { name: ["=", ""] },
        }));
    },

    device_type(frm) {
        const applied = frm._applied_device_setup;
        if (frm.doc.device_model && applied?.model === frm.doc.device_model
            && applied.device_type !== frm.doc.device_type) return;
        return refresh_device_references(frm);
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
        const has_readings = () => doc.readings?.length || doc.axis_2_readings?.length;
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
        if (doc.readings?.length || doc.axis_2_readings?.length) {
            const confirmed = await new Promise(resolve => frappe.confirm(
                __("Changing the Model will clear all readings and replace the measurement setup on both axes. Continue?"),
                () => resolve(true), () => resolve(false),
            ));
            if (!confirmed) return restore();
            if (!current()) return;
        }
        frm.clear_table("readings");
        frm.clear_table("axis_2_readings");
        frm.clear_table("results");
        for (const axis of setup.axes) frm.add_child("results", axis);
        frm._applied_device_setup = { model, device_type: setup.header.device_type };
        frappe.utils.add_link_title("Calibration Device Model", model, setup.header.instrument_model);
        frappe.utils.add_link_title("Calibration Device Type", setup.header.device_type, setup.header.instrument_type);
        await frm.set_value({ ...setup.header, model_axes_v2: 1 });
        if (current() && frm._device_references?.device !== doc.device_type) await refresh_device_references(frm);
        ["results", "readings", "axis_2_readings"].forEach(field => frm.refresh_field(field));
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
        const { message } = company
            ? await frappe.db.get_value("Company", company, ["custom_calibration_ulr_number", "default_letter_head"])
            : {};
        if (frm.doc.company === company) {
            const values = { ulr_number: message?.custom_calibration_ulr_number || null };
            if (!frm.doc.letter_head || frm.doc.letter_head === frm._company_default_letter_head) {
                values.letter_head = message?.default_letter_head || null;
            }
            frm._company_default_letter_head = message?.default_letter_head || null;
            await frm.set_value(values);
        }
    },

    async onload(frm) {
        frm._applied_instrument = frm.doc.customer_instrument;
        frm._applied_device_setup = { model: frm.doc.device_model, device_type: frm.doc.device_type };
        if (frm.doc.docstatus === 0) await set_due_date_default(frm, true);
        if (frm.doc.docstatus === 0) await refresh_device_references(frm, true);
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
        format_readings(frm);
        const selections = frm._axis_master_selections ||= new WeakMap();
        for (const row of frm.doc.results || []) {
            if (!selections.has(row)) selections.set(row, row.calibration_master || null);
        }
        const grid = frm.get_field("results").grid;
        grid.cannot_add_rows = true;
        grid.df.cannot_delete_rows = true;
        for (const field of ["readings", "axis_2_readings"]) {
            frm.get_field(field).grid.cannot_add_rows = true;
        }
        const canEditIssuedInvoice = frappe.user.has_role("Calibration Manager");
        frm.set_df_property("sales_invoice", "read_only",
            frm.doc.docstatus === 1 && !canEditIssuedInvoice ? 1 : 0);
        if (frm.doc.docstatus !== 1) return;

        const method = "/api/method/osduo_calibration.api.download_pdf";
        const openPdf = (kind) => {
            const params = new URLSearchParams({ name: frm.doc.name, kind });
            window.open(`${method}?${params}`, "_blank", "noopener");
        };
        frm.add_custom_button(__("Certificate PDF"), () => openPdf("certificate"));
        frm.add_custom_button(__("Certificate PDF (Reference Preview)"), () => openPdf("certificate-reference"));
        frm.add_custom_button(__("Sticker PDF"), () => openPdf("sticker"));
    },
});

async function refresh_device_references(frm, preserve_existing = false) {
    const doc = frm.doc;
    if (doc.docstatus !== 0 || (doc.workflow_state || "Draft") !== "Draft") return;
    const device = doc.device_type;
    const token = {};
    frm._device_reference_request = token;
    const catalogs = { calibration_procedure: "Calibration Procedure", reference_standard: "Reference Standard" };
    const { message: choices } = device ? await frappe.call({
        method: "osduo_calibration.device_references.get_device_reference_options",
        args: { device_type: device },
    }) : { message: { calibration_procedure: [], reference_standard: [] } };
    if (frm.doc !== doc || doc.device_type !== device || frm._device_reference_request !== token || !choices) return;
    frm._device_references = { device, choices };
    const fields = {};
    for (const [field, doctype] of Object.entries(catalogs)) {
        const matches = choices[field] || [];
        for (const row of matches) frappe.utils.add_link_title(doctype, row.name, row.label);
        if ((preserve_existing && doc[field]) || matches.some(row => row.name === doc[field])) continue;
        if (matches.length === 1) fields[field] = matches[0].name;
        else if (doc[field]) fields[field] = null;
    }
    if (Object.keys(fields).length) await frm.set_value(fields);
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
        if (![1, 2].includes(axis) || axis > frm.doc.measuring_axes || axis_setup(frm, axis) !== setup) {
            return frappe.msgprint(__("Select a valid axis number before loading master readings."));
        }
        const selections = frm._axis_master_selections ||= new WeakMap();
        const previous = selections.get(setup) || null;
        // Reverting a selection also triggers this form event.
        if (masterName === previous) return;
        const field = axis === 2 ? "axis_2_readings" : "readings";
        const hasReadings = () => Boolean(frm.doc[field]?.length);
        const keepExisting = async () => {
            if (previous || frm.doc[field].some(row => row.source_calibration_master)) {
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
                method: "osduo_calibration.calibration.doctype.calibration_master.calibration_master.get_axis_readings",
                args: { master_name: masterName, unit_system: setup.unit_system || "Metric" },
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

frappe.ui.form.on("Calibration Reading", {
    nominal_mm: preview_reading,
    self_error_length: preview_reading,
    series_1: preview_reading,
    series_2: preview_reading,
    series_3: preview_reading,
    readings_remove: frm => preview_axis_summary(frm, 1),
    axis_2_readings_remove: frm => preview_axis_summary(frm, 2),
});

function preview_reading(frm, cdt, cdn) {
    const row = locals[cdt]?.[cdn];
    if (!row || frm.doc.docstatus !== 0) return;
    const axis = row.parentfield === "axis_2_readings" ? 2 : 1;
    return Promise.all([update_reading_preview(frm, row, axis), preview_axis_summary(frm, axis)]);
}

function axis_setup(frm, axis) {
    return (frm.doc.results || []).find(result => Number(result.axis_number) === axis);
}

function error_unit_factor(setup) {
    return setup.unit_system === "Inches" ? 1000000 : 1000;
}

function reading_preview(row, setup) {
    const numeric = value => {
        if (value == null || !String(value).trim()) return null;
        const number = Number(value);
        return Number.isFinite(number) ? number : null;
    };
    const nominal = numeric(row.nominal_mm);
    const correction = numeric(row.self_error_length);
    const [first, second, third] = [row.series_1, row.series_2, row.series_3].map(numeric);
    let avg = null;
    let deviation = null;
    if (setup?.measurement_group && nominal != null && nominal >= 0 && correction != null && first != null) {
        if (setup.measurement_group === "Frontal Squareness") {
            if (!String(row.series_2 ?? "").trim() && !String(row.series_3 ?? "").trim()) {
                deviation = first / error_unit_factor(setup) - correction;
            }
        } else if (second != null && third != null) {
            avg = (first + second + third) / 3;
            deviation = avg - nominal - correction;
        }
    }
    return { average_mm: avg, deviation_length: deviation };
}

function update_reading_preview(frm, row, axis) {
    // Desk previews immediately; the server recalculates with Decimal on save.
    return frappe.model.set_value(row.doctype, row.name, reading_preview(row, axis_setup(frm, axis)));
}

function preview_axis_summary(frm, axis) {
    const setup = axis_setup(frm, axis);
    if (!setup || frm.doc.docstatus !== 0) return;
    const rows = (axis === 2 ? frm.doc.axis_2_readings : frm.doc.readings) || [];
    const deviations = rows.map(row => reading_preview(row, setup).deviation_length)
        .filter(value => value != null)
        .map(value => value * error_unit_factor(setup));
    const scale = 10 ** error_precision(setup);
    const round = value => Math.sign(value) * Math.round(Math.abs(value) * scale + 1e-8) / scale;
    const min = deviations.length ? round(Math.min(...deviations)) : null;
    const max = deviations.length ? round(Math.max(...deviations)) : null;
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

function format_readings(frm) {
    const current = frm.doc.docstatus === 0 || frm.doc.report_precision_v2;
    for (const field of ["readings", "axis_2_readings", "results"]) {
        const grid = frm.get_field(field)?.grid;
        const isResult = field === "results";
        const columns = isResult ? ["minimum_um", "maximum_um", "span_um"] : ["average_mm", "deviation_length"];
        for (const column of columns) {
            const docfield = grid?.get_docfield(column);
            if (docfield) {
                docfield.formatter = (value, df, options, row) => {
                    const axisNo = row?.parentfield === "axis_2_readings" ? 2 : 1;
                    const result = isResult ? row : axis_setup(frm, axisNo);
                    if (column === "average_mm" && result?.measurement_group === "Frontal Squareness") return "";
                    const precision = isResult
                        ? (frm.doc.docstatus === 0 || frm.doc.metrology_precision ? error_precision(result)
                            : current ? report_precision(result) : 2)
                        : current ? report_precision(result)
                            : result?.unit_system === "Inches" ? 6 : (frm.doc.signed_deviation ? 4 : 3);
                    return frappe.form.formatters.Float(value, { ...df, precision },
                        { ...options, always_show_decimals: true }, row);
                };
            }
        }
    }
}
