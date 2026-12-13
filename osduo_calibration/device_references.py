import frappe
from frappe import _


CATALOGS = {
    "calibration_procedure": ("Calibration Procedure", "procedure_name"),
    "reference_standard": ("Reference Standard", "standard_name"),
}


def read_reference(field, name):
    doctype, title_field = CATALOGS[field]
    reference = frappe.get_doc(doctype, name)
    reference.check_permission("read")
    return {"name": reference.name, "label": reference.get(title_field)}


@frappe.whitelist()
def get_device_reference_defaults(device_type: str):
    device = frappe.get_doc("Calibration Device Type", device_type)
    device.check_permission("read")
    return {field: read_reference(field, device.get(field)) if device.get(field) else None for field in CATALOGS}


def resolve_device_reference(field, name, device_type, *, keep_existing=False):
    doctype, _title_field = CATALOGS[field]
    if not (name and keep_existing):
        default = frappe.db.get_value("Calibration Device Type", device_type, field) if device_type else None
        if not default:
            frappe.throw(_("Set a {0} on the selected Device Type.").format(_(doctype)))
        if name and name != default:
            frappe.throw(_("The selected {0} does not match the selected Device Type.").format(_(doctype)))
        name = default
    reference = read_reference(field, name)
    return reference["name"], reference["label"]
