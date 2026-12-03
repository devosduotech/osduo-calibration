import frappe
from frappe import _

from osduo_calibration.workflow import (
    CANCELLED, DOCTYPE, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, SEND,
)


WORKFLOW = "OSDuo Calibration Certificate"


def ensure_workflow():
    for role in (ENGINEER, MANAGER):
        if not frappe.db.exists("Role", role):
            frappe.get_doc(doctype="Role", role_name=role, desk_access=1).insert(
                ignore_permissions=True
            )

    active = frappe.db.get_value("Workflow", {"document_type": DOCTYPE, "is_active": 1})
    if active and active != WORKFLOW:
        frappe.throw(_("Review the existing Calibration Certificate workflow before installing OSDuo Phase 1."))
    if frappe.db.exists("Workflow", WORKFLOW):
        if not active:
            frappe.throw(_("Activate the OSDuo Calibration Certificate workflow before migrating."))
        return

    states = [
        (DRAFT, 0, ENGINEER, "Primary"),
        (PENDING, 0, MANAGER, "Warning"),
        (ISSUED, 1, MANAGER, "Success"),
        (CANCELLED, 2, MANAGER, "Danger"),
    ]
    for state, _, _, style in states:
        if not frappe.db.exists("Workflow State", state):
            frappe.get_doc(doctype="Workflow State", workflow_state_name=state, style=style).insert(
                ignore_permissions=True
            )
    for action in (SEND, ISSUE):
        if not frappe.db.exists("Workflow Action Master", action):
            frappe.get_doc(doctype="Workflow Action Master", workflow_action_name=action).insert(
                ignore_permissions=True
            )

    frappe.get_doc(
        doctype="Workflow",
        workflow_name=WORKFLOW,
        document_type=DOCTYPE,
        is_active=1,
        override_status=1,
        send_email_alert=0,
        workflow_state_field="workflow_state",
        states=[
            {"state": state, "doc_status": status, "allow_edit": role}
            for state, status, role, _ in states
        ],
        transitions=[
            {"state": DRAFT, "action": SEND, "next_state": PENDING, "allowed": ENGINEER,
             "allow_self_approval": 1},
            {"state": PENDING, "action": ISSUE, "next_state": ISSUED, "allowed": MANAGER,
             "allow_self_approval": 0},
        ],
    ).insert(ignore_permissions=True)
