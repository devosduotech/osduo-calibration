frappe.ui.form.on("Calibration Certificate", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) return;
        const method = "/api/method/trimaster_calibration.api.download_pdf";
        const openPdf = (kind) => {
            const params = new URLSearchParams({ name: frm.doc.name, kind });
            window.open(`${method}?${params}`, "_blank", "noopener");
        };
        frm.add_custom_button(__("Certificate PDF"), () => openPdf("certificate"));
        frm.add_custom_button(__("Sticker PDF"), () => openPdf("sticker"));
    },
});
