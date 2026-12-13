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
    is_combination(frm, cdt, cdn) {
        if (!locals[cdt][cdn].is_combination) {
            return frappe.model.set_value(cdt, cdn, { component_sizes: null, combination: null });
        }
    },

    select_components(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.is_combination) return;
        const sizes = new Set();
        for (const reading of frm.doc.readings || []) {
            const input = String(reading.nominal_size ?? "").trim();
            const size = Number(input);
            if (!reading.is_combination && /^\+?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(input)
                && Number.isFinite(size) && size <= 1000000) {
                sizes.add(size);
            }
        }
        if (sizes.size < 2) return frappe.msgprint(__("Enter at least two distinct direct nominal sizes first."));

        let selected = [];
        try {
            selected = JSON.parse(row.component_sizes || "[]").map(Number);
        } catch {
            // An invalid stored selection can be replaced using this dialog.
        }
        const dialog = new frappe.ui.Dialog({
            title: __("Select Direct Readings"),
            fields: [{
                fieldname: "sizes", fieldtype: "MultiCheck", label: __("Component Nominal Sizes"),
                sort_options: false, columns: 3,
                options: [...sizes].sort((a, b) => a - b).map(size => ({
                    label: String(size), value: String(size), checked: selected.includes(size),
                })),
            }],
            primary_action_label: __("Use Combination"),
            async primary_action({ sizes: checked }) {
                if (!checked || checked.length < 2) return frappe.msgprint(__("Select at least two direct readings."));
                if (!(frm.doc.readings || []).includes(row) || !row.is_combination) return dialog.hide();
                const ordered = [...checked].sort((a, b) => Number(a) - Number(b));
                await frappe.model.set_value(cdt, cdn, {
                    component_sizes: JSON.stringify(ordered),
                    combination: ordered.join(" + "),
                });
                dialog.hide();
            },
        });
        dialog.show();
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
