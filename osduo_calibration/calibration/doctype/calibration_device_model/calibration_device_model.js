frappe.ui.form.on("Calibration Device Model", {
    setup(frm) {
        frm.set_query("measurement_group_link", "axis_configurations", () => ({ filters: { disabled: 0 } }));
    },
});
