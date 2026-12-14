frappe.ui.form.on("Calibration Device Type", {
    setup(frm) {
        frm.set_query("calibration_procedure", () => ({ filters: { docstatus: 1 } }));
    },
});
