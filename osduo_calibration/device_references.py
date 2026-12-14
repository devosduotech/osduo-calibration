import frappe
from frappe import _


CATALOGS = {
    "calibration_procedure": ("Calibration Procedure", "procedure_name"),
    "reference_standard": ("Reference Standard", "standard_name"),
}
LEGACY_LABELS = {"calibration_procedure": "procedure_reference", "reference_standard": "reference_method"}
AXIS_REFERENCE_FIELDS = {
    "calibration_procedure": ("calibration_procedure", "procedure_name_snapshot"),
    "reference_standard": ("device_reference_standard", "standard_name_snapshot"),
}
UNCERTAINTY_FIELDS = {"Metric": "expanded_uncertainty_um", "Inches": "expanded_uncertainty_uin"}
ACCREDITATION_FIELDS = ("ulr_number", "ulr_valid_till", "cc_number")


def legacy_reference_title(label):
    # These labels are plain text, not HTML. Preserve angle-bracket text
    # rather than letting the v16 HTML sanitizer interpret and remove it.
    return label.replace("<", "&lt;").replace(">", "&gt;")


def read_reference(field, name, *, require_submitted=False, for_update=False):
    doctype, title_field = CATALOGS[field]
    reference = frappe.get_doc(doctype, name, for_update=for_update)
    reference.check_permission("read")
    if field == "calibration_procedure" and require_submitted and reference.docstatus != 1:
        frappe.throw(_("Use a submitted Calibration Procedure. If it was cancelled, update the Device Type, "
                       "then clear and reload any readings taken against the old procedure."))
    return {"name": reference.name, "label": reference.get(title_field)}


def read_device_type(device_type):
    device = frappe.get_doc("Calibration Device Type", device_type)
    device.check_permission("read")
    return device
