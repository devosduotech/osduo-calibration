frappe.query_reports["Calibration Due Reminders"] = {
    filters: [
        { fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
        {
            fieldname: "instrument_status", label: __("Instrument Status"), fieldtype: "Select",
            options: ["", "Active", "Out for Calibration"],
        },
        {
            fieldname: "bucket", label: __("Reminder Bucket"), fieldtype: "Select",
            options: ["", "Overdue", "Due in 0–7 Days", "Due in 8–30 Days", "Needs Review", "Unscheduled"],
        },
    ],
};
