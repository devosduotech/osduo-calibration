frappe.ui.form.on("Calibration Master", {
    refresh: format_master_self_error,
    unit_system: format_master_self_error,
    next_due_date(frm) {
        return frm.set_value("enabled_for_calibration",
            Number(Boolean(frm.doc.next_due_date && frm.doc.next_due_date >= frappe.datetime.get_today())));
    },
});

frappe.ui.form.on("Calibration Master Reading", {
    self_error(frm, cdt, cdn) {
        const gridRow = frm.get_field("readings")?.grid?.grid_rows_by_docname[cdn];
        gridRow?.refresh_field("self_error_display");
        gridRow?.grid_form?.fields_dict?.self_error_display?.refresh();
    },
});

function format_master_self_error(frm) {
    const grid = frm.get_field("readings")?.grid;
    const df = grid?.get_docfield("self_error_display");
    if (!df) return;
    const formatter = (_value, _df, _opts, row) => {
        const value = row?.self_error;
        const unit = frm.doc.unit_system;
        if (value == null || !String(value).trim() || !Number.isFinite(Number(value))
            || !["Metric", "Inches"].includes(unit)) return "";
        const inches = unit === "Inches";
        return `${(Number(value) * (inches ? 1000000 : 1000)).toFixed(2)} ${inches ? "µin" : "µm"}`;
    };
    df.formatter = formatter;
    for (const row of frm.doc.readings || []) {
        const display = frappe.meta.get_docfields(row.doctype, row.name, null, grid.docfields)
            .find(field => field.fieldname === "self_error_display");
        if (display) display.formatter = formatter;
        const control = grid.grid_rows_by_docname?.[row.name]?.grid_form?.fields_dict?.self_error_display;
        if (control) control.df.formatter = formatter;
    }
    frm.refresh_field("readings");
}
