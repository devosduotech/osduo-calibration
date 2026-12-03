frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
        frm.set_query("sales_order", () => ({ filters: { docstatus: 1 } }));
        frm.set_query("address", () => ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: frm.doc.customer
                ? { link_doctype: "Customer", link_name: frm.doc.customer, disabled: 0 }
                : { name: ["=", ""] },
        }));
        frm.set_query("sales_invoice", () => ({
            filters: frm.doc.company
                ? { customer: frm.doc.customer, company: frm.doc.company, docstatus: 1 }
                : { name: ["=", ""] },
        }));
    },

    async sales_order(frm) {
        const order = frm.doc.sales_order;
        const { message } = order
            ? await frappe.db.get_value("Sales Order", order, ["customer", "company"])
            : { message: null };
        if (frm.doc.sales_order !== order) return;
        await frm.set_value({
            customer: message?.customer || null,
            company: message?.company || null,
        });
        await frm.set_value("sales_invoice", null);
    },

    onload(frm) {
        if (!frm.is_new() || !frm.doc.amended_from) return;

        // Frappe can copy fields on Amend despite no_copy.
        const original = frappe.get_doc(frm.doctype, frm.doc.amended_from);
        if (!frm._osduo_amendment_initialized) {
            frm._osduo_amendment_initialized = true;
            const fields = {
                workflow_state: "Draft",
                authorized_by: null,
                authorized_user: null,
                verification_token: null,
                issuer_name: null,
                issuer_address: null,
                sales_invoice: null,
            };
            if (original && frm.doc.certificate_number === original.certificate_number) {
                fields.certificate_number = null;
            }
            return frm.set_value(fields);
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
