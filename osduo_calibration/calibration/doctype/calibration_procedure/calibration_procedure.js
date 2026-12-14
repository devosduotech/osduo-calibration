frappe.ui.form.on("Calibration Procedure", {
    setup(frm) {
        // A superseded procedure remains an audit reference on issued
        // certificates. Do not offer to cancel those certificates as well.
        frm.ignore_doctypes_on_cancel_all = [
            ...new Set([...(frm.ignore_doctypes_on_cancel_all || []), "Calibration Certificate"]),
        ];
    },
});
