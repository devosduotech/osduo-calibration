import frappe

from osduo_calibration.device_references import legacy_reference_title


def execute():
    def ensure(doctype, label_field, label):
        if not label or not label.strip():
            return None
        label = legacy_reference_title(label)
        return (
            frappe.db.get_value(doctype, {label_field: label}, "name")
            or frappe.get_doc({"doctype": doctype, label_field: label}).insert(ignore_permissions=True).name
        )

    masters = {
        row.name: ensure("Calibration Master", "master_name", row.standard_name)
        for row in frappe.get_all("Calibration Reference Standard", fields=["name", "standard_name"])
    }
    procedures = {
        label: ensure("Calibration Procedure", "procedure_name", label)
        for label in frappe.get_all("Calibration Certificate", pluck="procedure_reference", distinct=True)
    }
    standards = {
        label: ensure("Reference Standard", "standard_name", label)
        for label in frappe.get_all("Calibration Certificate", pluck="reference_method", distinct=True)
    }
    # Build the catalogs from legacy values, including those on archived certificates
    # so they can be selected on amendments. Only modify open certificates and rows.
    if frappe.get_meta("Calibration Certificate").has_field("calibration_procedure"):
        for row in frappe.get_all(
            "Calibration Certificate", filters={"docstatus": 0},
            fields=["name", "procedure_reference", "reference_method", "calibration_procedure", "reference_standard"],
        ):
            changes = {}
            if not row.calibration_procedure and procedures.get(row.procedure_reference):
                changes["calibration_procedure"] = procedures[row.procedure_reference]
            if not row.reference_standard and standards.get(row.reference_method):
                changes["reference_standard"] = standards[row.reference_method]
            if changes:
                frappe.db.set_value("Calibration Certificate", row.name, changes, update_modified=False)
    for row in frappe.get_all(
        "Calibration Result", filters={"docstatus": 0, "parenttype": "Calibration Certificate"},
        fields=["name", "reference_standard", "calibration_master"],
    ):
        if not row.calibration_master and masters.get(row.reference_standard):
            frappe.db.set_value("Calibration Result", row.name, "calibration_master",
                                masters[row.reference_standard], update_modified=False)
