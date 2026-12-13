frappe.ui.form.on("Calibration Instrument", {
    setup(frm) {
        frm.set_query("customer_address", () => frm.doc.customer ? ({
            query: "frappe.contacts.doctype.address.address.address_query",
            filters: { link_doctype: "Customer", link_name: frm.doc.customer, disabled: 0 },
        }) : { filters: { name: ["=", ""] } });
    },

    customer(frm) {
        return frm.set_value("customer_address", null);
    },

    async device_model(frm) {
        const model = frm.doc.device_model;
        const { message } = model ? await frappe.db.get_value("Calibration Device Model", model, "device_type") : {};
        if (frm.doc.device_model !== model) return;
        const type = message?.device_type;
        const { message: label } = type ? await frappe.db.get_value("Calibration Device Type", type, "device_type") : {};
        if (frm.doc.device_model === model) {
            await frm.set_value({ device_type: type || null, device_type_title: label?.device_type || null });
        }
    },

    async refresh(frm) {
        const name = frm.doc.name;
        const field = frm.get_field("calibration_history").$wrapper;
        frm._calibration_history_table?.destroy();
        frm._calibration_history_table = null;
        field.empty();
        if (frm.is_new()) return;
        const request = {};
        frm._calibration_history_request = request;
        const { message } = await frappe.call({
            method: "osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument.calibration_history",
            args: { instrument: name },
        });
        if (frm.doc.name !== name || frm._calibration_history_request !== request || !message) return;
        const { records: history, summary } = message;
        const escape = value => frappe.utils.escape_html(String(value ?? ""));
        const date = value => escape(value ? frappe.datetime.str_to_user(value) : "");
        const link = (name, label) => name
            ? `<a href="/app/calibration-certificate/${encodeURIComponent(name)}">${escape(label || name)}</a>` : "";
        const status = summary.needs_review ? __("Needs Review") : (summary.source || __("Unscheduled"));
        field.html(`<dl>
            <dt>${escape(__("Renewal Status"))}</dt><dd>${escape(status)}</dd>
            <dt>${escape(__("Latest Certificate"))}</dt><dd>${link(summary.certificate, summary.certificate_number) || "—"}</dd>
            <dt>${escape(__("Last Calibration"))}</dt><dd>${date(summary.calibration_date) || "—"}</dd>
            <dt>${escape(__("Next Due On"))}</dt><dd>${date(summary.due_date) || "—"}</dd>
        </dl>`);
        if (!history.length) {
            field.append($("<p>").text(__("No issued or cancelled certificates are available for this instrument.")));
            return;
        }
        const columns = [
            ["Certificate", 180, (value, row) => link(history[row.meta.rowIndex].name, value)],
            ["Customer at Issue", 180, escape],
            ["Calibration Date", 125, date],
            ["Issue Date", 105, date],
            ["Next Due On", 115, date],
            ["Status", 100, escape],
            ["Amended From", 180, value => link(value)],
        ].map(([label, width, format]) => ({ name: escape(__(label)), width, format, editable: false }));
        const container = $("<div>").appendTo(field);
        frm._calibration_history_table = new frappe.DataTable(container.get(0), {
            columns,
            data: history.map(row => [
                row.certificate_number || row.name, row.customer_name || "", row.calibration_date || "",
                row.issue_date || "", row.due_date || "", __(row.workflow_state), row.amended_from || "",
            ]),
            serialNoColumn: false,
            checkboxColumn: false,
            translations: frappe.utils.datatable.get_translations(),
        });
    },
});
