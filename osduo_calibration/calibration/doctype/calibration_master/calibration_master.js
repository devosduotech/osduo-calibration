frappe.ui.form.on("Calibration Master", {
    next_due_date(frm) {
        return frm.set_value("enabled_for_calibration",
            Number(Boolean(frm.doc.next_due_date && frm.doc.next_due_date >= frappe.datetime.get_today())));
    },
});

frappe.ui.form.on("Calibration Master Reading", {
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
