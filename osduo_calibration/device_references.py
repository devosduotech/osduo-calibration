import frappe
from frappe import _


APPLICABILITY = "Calibration Device Applicability"
CATALOGS = {
    "calibration_procedure": ("Calibration Procedure", "procedure_name"),
    "reference_standard": ("Reference Standard", "standard_name"),
}


def device_reference_options(field, device_type):
    if not device_type:
        return []
    doctype, title_field = CATALOGS[field]
    names = frappe.get_all(
        APPLICABILITY, filters={"parenttype": doctype, "parentfield": "device_types", "device_type": device_type},
        pluck="parent", distinct=True,
    )
    if not names:
        return []
    return [
        {"name": row.name, "label": row.get(title_field)} for row in frappe.get_list(
            doctype, filters={"name": ["in", names]}, fields=["name", title_field],
            order_by=f"{title_field} asc, name asc", limit_page_length=0,
        )
    ]


@frappe.whitelist()
def get_device_reference_options(device_type: str):
    frappe.get_doc("Calibration Device Type", device_type).check_permission("read")
    return {field: device_reference_options(field, device_type) for field in CATALOGS}


def resolve_device_reference(field, name, device_type, *, keep_existing=False):
    doctype, title_field = CATALOGS[field]
    if not name:
        matches = device_reference_options(field, device_type)
        if len(matches) != 1:
            if not matches:
                frappe.throw(_("No {0} is assigned to this Device Under Calibration. Update the catalog.").format(_(doctype)))
            frappe.throw(_("Select a {0} for this Device Under Calibration.").format(_(doctype)))
        name = matches[0]["name"]
    reference = frappe.get_doc(doctype, name)
    reference.check_permission("read")
    if not keep_existing and not any(row.device_type == device_type for row in reference.device_types):
        frappe.throw(_("The selected {0} is not assigned to this Device Under Calibration.").format(_(doctype)))
    return name, reference.get(title_field)
