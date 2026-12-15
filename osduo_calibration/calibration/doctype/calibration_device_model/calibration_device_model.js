frappe.ui.form.on("Calibration Device Model", {
    setup(frm) {
        frm.set_query("measurement_group_link", "axis_configurations", () => ({ filters: { disabled: 0 } }));
    },
});

frappe.ui.form.on("Calibration Model Nominal Size", {
    repeatability(_frm, cdt, cdn) {
        const row = locals[cdt]?.[cdn];
        if (row?.repeatability && !row.repeatability_count) {
            return frappe.model.set_value(cdt, cdn, "repeatability_count", 10);
        }
    },
});
