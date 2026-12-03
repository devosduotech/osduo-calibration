frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
        frm.set_query("address", () => ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: frm.doc.customer
                ? { link_doctype: "Customer", link_name: frm.doc.customer, disabled: 0 }
                : { name: ["=", ""] },
        }));
        for (const field of ["sales_order", "sales_invoice"]) {
            frm.set_query(field, () => ({
                filters: frm.doc.customer ? { customer: frm.doc.customer } : { name: ["=", ""] },
            }));
        }
    },

    onload(frm) {
        if (!frm.is_new() || !frm.doc.amended_from) return;

        const original = frappe.get_doc(frm.doctype, frm.doc.amended_from);
        if (original && frm.doc.certificate_number === original.certificate_number) {
            return frm.set_value({
                certificate_number: null,
                authorized_by: null,
                authorized_user: null,
                verification_token: null,
            });
        }
    },

    customer(frm) {
        return frm.set_value({
            address: null,
            customer_name: null,
            customer_address: null,
            sales_order: null,
            sales_invoice: null,
        });
    },

    address(frm) {
        frm.set_value("customer_address", null);
    },

    refresh(frm) {
        const canEditIssuedInvoice = frappe.session.user === "Administrator"
            || frappe.user.has_role("Calibration Approver");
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
