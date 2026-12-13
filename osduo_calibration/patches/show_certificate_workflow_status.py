import frappe
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.device_references import AXIS_REFERENCE_FIELDS, CATALOGS, LEGACY_LABELS
from osduo_calibration.install import WORKFLOW
from osduo_calibration.workflow import DOCTYPE


def execute():
    if frappe.db.get_value("Workflow", {"name": WORKFLOW, "document_type": DOCTYPE, "is_active": 1},
                           "override_status"):
        workflow = frappe.get_doc("Workflow", WORKFLOW)
        workflow.override_status = 0
        workflow.save(ignore_permissions=True)

    # Keep stored Company data available for the lab to review, but never
    # infer accreditation scope by copying a Company value to Device Types.
    for field in ("custom_calibration_ulr_number", "custom_calibration_ulr_valid_till"):
        name = frappe.db.exists("Custom Field", {"dt": "Company", "fieldname": field})
        if name:
            frappe.db.set_value("Custom Field", name, {"hidden": 1, "read_only": 1}, update_modified=False)
    frappe.clear_cache(doctype="Company")
    move_open_references()


def move_open_references():
    legacy_links = [field for field in LEGACY_LABELS if frappe.db.has_column(DOCTYPE, field)]
    for certificate in frappe.get_all(
        DOCTYPE, filters={"docstatus": 0}, fields=["name", *legacy_links, *LEGACY_LABELS.values()],
    ):
        defaults = {}
        for field, (target, snapshot) in AXIS_REFERENCE_FIELDS.items():
            doctype, title_field = CATALOGS[field]
            label = certificate.get(LEGACY_LABELS[field])
            name = certificate.get(field)
            title = frappe.db.get_value(doctype, name, title_field) if name else None
            if not title and label:
                title = sanitize_html(label)
                name = frappe.db.get_value(doctype, {title_field: title}, "name")
            if name and title:
                defaults[target] = (name, snapshot, label or title)
        if not defaults:
            continue
        for row in frappe.get_all(
            "Calibration Result",
            filters={"parent": certificate.name, "parenttype": DOCTYPE, "parentfield": "results", "docstatus": 0},
            fields=["name", *defaults],
        ):
            updates = {}
            for target, (name, snapshot, label) in defaults.items():
                if not row.get(target):
                    updates.update({target: name, snapshot: label})
            if updates:
                frappe.db.set_value("Calibration Result", row.name, updates, update_modified=False)
