from contextvars import ContextVar

import frappe
from frappe import _
from frappe.model.workflow import apply_workflow as frappe_apply_workflow


DOCTYPE = "Calibration Certificate"
ENGINEER = "Calibration Engineer"
MANAGER = "Calibration Manager"
DRAFT = "Draft"
PENDING = "Pending Approval"
ISSUED = "Issued"
CANCELLED = "Cancelled"
SEND = "Submit for Approval"
ISSUE = "Approve & Issue"
RETURN = "Return to Draft"

_action = ContextVar("osduo_calibration_workflow_action", default=None)


def require_role(role):
    if role not in frappe.get_roles():
        frappe.throw(_("This action requires the {0} role.").format(_(role)), frappe.PermissionError)


def require_workflow_action(name, action, role):
    require_role(role)
    if _action.get() != (name, action):
        frappe.throw(_("Use the {0} workflow action.").format(_(action)), frappe.PermissionError)


@frappe.whitelist()
def apply_workflow(doc, action):
    """Keep Frappe's workflow engine; mark only this certificate's Desk action as authorized."""
    data = frappe.parse_json(doc)
    if data.get("doctype") != DOCTYPE:
        return frappe_apply_workflow(doc, action)

    if frappe.request and frappe.request.method != "POST":
        frappe.throw(_("Use POST for Calibration Certificate workflow actions."), frappe.PermissionError)
    marker = _action.set((data.get("name"), action))
    try:
        # Frappe reloads the document from the database and enforces the active workflow.
        return frappe_apply_workflow(data, action)
    finally:
        _action.reset(marker)
