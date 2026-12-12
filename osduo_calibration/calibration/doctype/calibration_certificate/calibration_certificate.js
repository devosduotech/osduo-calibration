frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
        frm.set_query("calibrated_by_user", () => ({
            query: "osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate.calibration_engineer_query",
        }));
        frm.set_query("sales_order", () => ({ filters: { docstatus: 1 } }));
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

    async device_type(frm) {
        const { device_type, device_model } = frm.doc;
        if (frm.doc.docstatus !== 0 || !device_type || !device_model) return;
        const { message } = await frappe.db.get_value("Calibration Device Model", device_model, "device_type");
        if (frm.doc.device_type === device_type && frm.doc.device_model === device_model
            && message?.device_type && message.device_type !== device_type) {
            await frm.set_value("device_model", null);
        }
    },

    async device_model(frm) {
        if (frm.doc.docstatus !== 0) return;
        const doc = frm.doc;
        const model = doc.device_model;
        if (!model) return frm.set_value("measuring_range", null);
        const { message } = await frappe.call({
            method: "frappe.client.get",
            args: { doctype: "Calibration Device Model", name: model },
        });
        if (frm.doc !== doc || doc.device_model !== model || !message?.device_type) return;
        if (doc.device_type && doc.device_type !== message.device_type) {
            return frm.set_value("device_model", null);
        }
        await frm.set_value({ device_type: message.device_type, measuring_range: model_range_summary(message) });
        if (frm.doc === doc && doc.device_model === model) await apply_model_axes(frm, message);
    },

    async sales_order(frm) {
        if (frm.doc.docstatus !== 0) return;
        const order = frm.doc.sales_order;
        if (!order) return frm.set_value("sales_invoice", null);
        const { message } = await frappe.db.get_value(
            "Sales Order", order, ["customer", "company", "customer_address", "po_no"],
        );
        if (frm.doc.sales_order !== order || !message?.company) return;
        frm._applying_sales_order = true;
        try {
            await frm.set_value({
                customer: message.customer,
                company: message.company,
                address: message.customer_address || null,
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
            ? await frappe.db.get_value("Company", company, "custom_calibration_ulr_number")
            : {};
        if (frm.doc.company === company) {
            await frm.set_value("ulr_number", message?.custom_calibration_ulr_number || null);
        }
    },

    async onload(frm) {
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
        if (!frm.doc.results?.length && !frm.doc.readings?.length) sync_axis_rows(frm);
    },

    calibration_date(frm) {
        return set_due_date_default(frm);
    },

    measuring_axes(frm) {
        if (!frm._applying_model_axes) sync_axis_rows(frm);
    },

    customer(frm) {
        if (frm._applying_sales_order) return;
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
        frm.add_custom_button(__("Sticker PDF"), () => openPdf("sticker"));
    },
});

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
    async load_master_readings(frm, cdt, cdn) {
        const setup = locals[cdt]?.[cdn];
        const axis = Number(setup?.axis_number);
        const masterName = setup?.calibration_master;
        const isDraft = () => frm.doc.docstatus === 0 && (frm.doc.workflow_state || "Draft") === "Draft";
        if (!isDraft() || !masterName) return;
        if (![1, 2].includes(axis) || axis > frm.doc.measuring_axes || axis_setup(frm, axis) !== setup) {
            return frappe.msgprint(__("Select a valid axis number before loading master readings."));
        }
        const field = axis === 2 ? "axis_2_readings" : "readings";
        const hasReadings = () => Boolean(frm.doc[field]?.length);
        const showExisting = () => frappe.msgprint(__("Axis {0} already has readings. Nothing was replaced.", [axis]));
        if (hasReadings()) return showExisting();
        const doc = frm.doc;
        const { message: master } = await frappe.call({
            method: "frappe.client.get",
            args: { doctype: "Calibration Master", name: masterName },
        });
        if (frm.doc !== doc || !isDraft()
            || axis > doc.measuring_axes || axis_setup(frm, axis) !== setup
            || setup.calibration_master !== masterName || !master) return;
        if (hasReadings()) return showExisting();
        if (!master.readings?.length) return frappe.msgprint(__("This Calibration Master has no readings to load."));
        if (master.unit_system !== (setup.unit_system || "Metric")) {
            return frappe.msgprint(__("The Calibration Master and Axis {0} must use the same unit system.", [axis]));
        }
        if (!master.certificate_number?.trim() || !master.calibration_date || !master.next_due_date) {
            return frappe.msgprint(__("Complete the master Certificate Number, Calibration Date, and Next Due Date before loading its readings."));
        }
        for (const row of master.readings) {
            frm.add_child(field, {
                nominal_mm: row.nominal_size, self_error_length: row.self_error, source_calibration_master: masterName,
            });
        }
        await frappe.model.set_value(cdt, cdn, {
            loaded_master_cert_no: master.certificate_number,
            loaded_master_cal_date: master.calibration_date,
        });
        frm.refresh_field(field);
        frm.dirty();
    },
    async results_add(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        const used = new Set(frm.doc.results.filter(item => item.name !== cdn)
            .map(item => item.axis_number || item.idx));
        const available = [1, 2].find(axis => axis <= frm.doc.measuring_axes && !used.has(axis));
        if (available) await frappe.model.set_value(cdt, cdn, "axis_number", available);
        await refresh_measurements(frm);
    },
    axis_number: refresh_measurements,
    unit_system: refresh_measurements,
    measurement_group: refresh_measurements,
    results_remove: refresh_measurements,
});

const MODEL_AXIS_FIELDS = {
    measurement_group: __("Measurement Group"),
    unit_system: __("Unit System"),
    measuring_range: __("Measuring Range"),
    least_count: __("Least Count"),
    thermal_expansion: __("Thermal Expansion Coefficient"),
};

function model_range_summary(model) {
    const axes = [...(model.axis_configurations || [])].sort((a, b) => (a.axis_no || a.idx) - (b.axis_no || b.idx));
    if (!axes.length) return model.measuring_range;
    if (axes.length === 1) return axes[0].measuring_range;
    const summary = axes.map(row => __("Axis {0}: {1}", [row.axis_no || row.idx, row.measuring_range])).join("; ");
    return Array.from(summary).length <= 140 ? summary : __("See Device Model axis ranges");
}

function is_axis_placeholder(row) {
    return !["measurement_group", "calibration_master", "uncertainty_um", "mpe_base_um", "mpe_divisor",
        "measuring_range", "least_count", "thermal_expansion"].some(field => row[field])
        && (row.unit_system || "Metric") === "Metric"
        && String(row.coverage_factor || "2") === "2"
        && String(row.confidence_percent || "95") === "95";
}

async function apply_model_axes(frm, model) {
    const count = Number(model.measuring_axes);
    const rows = model.axis_configurations || [];
    if (!rows.length || (frm.doc.workflow_state || "Draft") !== "Draft") return;
    const alert = message => frappe.show_alert({ message, indicator: "orange" }, 10);
    if (![1, 2].includes(count) || rows.length !== count) {
        return alert(__("This model's axis setup cannot be copied. Certificates support one or two configured axes."));
    }
    const grid = frm.get_field("results").grid;
    if (rows.some(row => ["measurement_group", "unit_system"].some(field =>
        !grid.get_docfield(field).options.split("\n").includes(row[field])
    ))) {
        return alert(__("This model uses a measurement group or unit system not supported by certificates. Axis setup was not copied."));
    }
    const axes = rows.map(row => ({
        axis_number: Number(row.axis_no || row.idx),
        ...Object.fromEntries(Object.keys(MODEL_AXIS_FIELDS).map(field => [field, row[field]])),
    })).sort((a, b) => a.axis_number - b.axis_number);
    if (frm.doc.readings?.length || frm.doc.axis_2_readings?.length
        || (frm.doc.results || []).some(row => !is_axis_placeholder(row))) {
        const differences = Number(frm.doc.measuring_axes) === count ? [] : [__("Measuring Axes")];
        for (const axis of axes) {
            const existing = axis_setup(frm, axis.axis_number);
            const fields = Object.entries(MODEL_AXIS_FIELDS)
                .filter(([field]) => (existing?.[field] || "") !== (axis[field] || ""))
                .map(([, label]) => label);
            if (fields.length) differences.push(__("Axis {0}: {1}", [axis.axis_number, fields.join(", ")]));
        }
        if (differences.length) {
            alert(__("Existing axis setup was kept. Model differences: {0}", [differences.join("; ")]));
        }
        return;
    }
    frm._applying_model_axes = true;
    try {
        await frm.set_value("measuring_axes", count);
        frm.clear_table("results");
        for (const axis of axes) frm.add_child("results", axis);
        if (count === 1) {
            const fields = {};
            for (const field of ["least_count", "thermal_expansion"]) {
                if (!frm.doc[field] && axes[0][field]) fields[field] = axes[0][field];
            }
            await frm.set_value(fields);
        }
        frm.refresh_field("results");
        frm.dirty();
    } finally {
        frm._applying_model_axes = false;
    }
}

frappe.ui.form.on("Calibration Reading", {
    nominal_mm: preview_reading,
    self_error_length: preview_reading,
    series_1: preview_reading,
    series_2: preview_reading,
    series_3: preview_reading,
    readings_remove: frm => preview_axis_summary(frm, 1),
    axis_2_readings_remove: frm => preview_axis_summary(frm, 2),
});

function refresh_measurements(frm) {
    format_readings(frm);
    if (frm.doc.docstatus !== 0) return;
    const tables = [frm.doc.readings || [], frm.doc.axis_2_readings || []];
    return Promise.all(tables.flatMap((rows, index) => [
        ...rows.map(row => update_reading_preview(frm, row, index + 1)),
        preview_axis_summary(frm, index + 1),
    ]));
}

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

function sync_axis_rows(frm) {
    const count = Number(frm.doc.measuring_axes);
    if (frm.doc.docstatus !== 0 || ![1, 2].includes(count)) return;
    if (count === 1 && !frm.doc.axis_2_readings?.length) {
        const second = (frm.doc.results || []).find(row => row.axis_number === 2);
        if (second && is_axis_placeholder(second)) {
            frappe.model.clear_doc(second.doctype, second.name);
        }
    }
    const used = new Set((frm.doc.results || []).map(row => row.axis_number || row.idx));
    for (let axis = 1; axis <= count; axis++) {
        if (!used.has(axis)) frm.add_child("results", { axis_number: axis });
    }
    // Filled setup rows and readings are never discarded when reducing the axes.
    frm.refresh_field("results");
    refresh_measurements(frm);
}
