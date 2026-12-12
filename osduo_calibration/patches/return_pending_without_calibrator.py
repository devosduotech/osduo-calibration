import frappe
from frappe import _

from osduo_calibration.workflow import DOCTYPE, DRAFT, PENDING


def execute():
    # Old pending records contain a name as text. Don't guess a User or leave
    # the record locked in a state where neither role can supply the link.
    names = frappe.get_all(
        DOCTYPE, filters={"docstatus": 0, "workflow_state": PENDING,
                          "calibrated_by_user": ["is", "not set"]},
        pluck="name",
    )
    for name in names:
        for action in frappe.get_all(
            "Workflow Action",
            filters={"reference_doctype": DOCTYPE, "reference_name": name,
                     "workflow_state": PENDING, "status": "Open"},
            pluck="name",
        ):
            frappe.delete_doc("Workflow Action", action, ignore_permissions=True)
        frappe.db.set_value(DOCTYPE, name, "workflow_state", DRAFT)
        frappe.get_doc(DOCTYPE, name).add_comment(
            "Info", _("Returned to Draft on upgrade so a Calibration Engineer can be selected in Calibrated By."),
        )
