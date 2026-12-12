import frappe
from frappe import _

from osduo_calibration.workflow import DOCTYPE, DRAFT, PENDING


def execute():
    for doc in frappe.get_all(
        DOCTYPE, filters={"docstatus": 0, "brand": ["is", "not set"]},
        fields=["name", "instrument_make", "workflow_state"],
    ):
        make = (doc.instrument_make or "").strip()
        brand = frappe.db.get_value("Brand", make, "name") if make else None
        if brand:
            frappe.db.set_value(DOCTYPE, doc.name, "brand", brand, update_modified=False)
        elif doc.workflow_state == PENDING:
            frappe.db.set_value(DOCTYPE, doc.name, "workflow_state", DRAFT)
            for action in frappe.get_all(
                "Workflow Action",
                filters={"reference_doctype": DOCTYPE, "reference_name": doc.name,
                         "workflow_state": PENDING, "status": "Open"},
                pluck="name",
            ):
                frappe.delete_doc("Workflow Action", action, ignore_permissions=True)
            frappe.get_doc(DOCTYPE, doc.name).add_comment(
                "Info", _("Returned to Draft on upgrade so a Brand can be selected in Make (Brand)."),
            )
