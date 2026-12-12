frappe.ui.form.on("Calibration Certificate", {
    setup(frm) {
        frm.set_query("calibrated_by_user", () => ({
            query: "osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate.calibration_engineer_query",
        }));
        frm.set_query("sales_order", () => ({ filters: { docstatus: 1 } }));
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

    async sales_order(frm) {
        const order = frm.doc.sales_order;
        if (!order) return frm.set_value("sales_invoice", null);
        const { message } = await frappe.db.get_value(
            "Sales Order", order, ["customer", "company", "customer_address", "po_no"],
        );
        if (frm.doc.sales_order !== order || !message?.customer) return;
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

    measuring_axes(frm) {
        sync_axis_rows(frm);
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
        refresh_reading_units(frm);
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

frappe.ui.form.on("Calibration Result", {
    async results_add(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        const used = new Set(frm.doc.results.filter(item => item.name !== cdn)
            .map(item => item.axis_number || item.idx));
        const available = [1, 2].find(axis => axis <= frm.doc.measuring_axes && !used.has(axis));
        if (available) await frappe.model.set_value(cdt, cdn, "axis_number", available);
        refresh_reading_units(frm);
    },
    axis_number: refresh_reading_units,
    unit_system: refresh_reading_units,
    measurement_group: refresh_reading_units,
    results_remove: refresh_reading_units,
});

function refresh_reading_units(frm) {
    for (const [axis, field] of [[1, "readings"], [2, "axis_2_readings"]]) {
        const setup = (frm.doc.results || []).find(row => Number(row.axis_number) === axis);
        const [length, error] = setup?.unit_system === "Inches" ? ["in", "µin"] : ["mm", "µm"];
        const description = setup?.measurement_group === "Frontal Squareness"
            ? __("Nominal position: {0}. Series 1, reference self error, and deviation: {1}. Leave Series 2 and 3 blank.", [length, error])
            : __("Nominal position and Series 1–3: {0}. Reference self error and deviation: {1}.", [length, error]);
        frm.set_df_property(field, "description", description);
        frm.get_field(field)?.grid?.set_grid_description?.();
    }
}

function sync_axis_rows(frm) {
    const count = Number(frm.doc.measuring_axes);
    if (frm.doc.docstatus !== 0 || ![1, 2].includes(count)) return;
    if (count === 1 && !frm.doc.axis_2_readings?.length) {
        const second = (frm.doc.results || []).find(row => row.axis_number === 2);
        if (second && !second.measurement_group && !second.uncertainty_um
            && !second.mpe_base_um && !second.mpe_divisor) {
            frappe.model.clear_doc(second.doctype, second.name);
        }
    }
    const used = new Set((frm.doc.results || []).map(row => row.axis_number || row.idx));
    for (let axis = 1; axis <= count; axis++) {
        if (!used.has(axis)) frm.add_child("results", { axis_number: axis });
    }
    // Filled setup rows and readings are never discarded when reducing the axes.
    frm.refresh_field("results");
    refresh_reading_units(frm);
}
