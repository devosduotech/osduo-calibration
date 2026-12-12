import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from osduo_calibration.workflow import (
    CANCELLED, DOCTYPE, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, RETURN, SEND,
)


WORKFLOW = "OSDuo Calibration Certificate"
ULR_FIELD = "custom_calibration_ulr_number"
ULR_VALID_TILL_FIELD = "custom_calibration_ulr_valid_till"
RETURN_TRANSITION = {"state": PENDING, "action": RETURN, "next_state": DRAFT, "allowed": MANAGER,
                     "allow_self_approval": 1}


def setup_calibration():
    ensure_workflow()
    create_custom_fields({
        "Company": [
            {"fieldname": ULR_FIELD, "label": "Calibration ULR Number",
             "fieldtype": "Data", "insert_after": "abbr"},
            {"fieldname": ULR_VALID_TILL_FIELD, "label": "Calibration ULR Valid Till",
             "fieldtype": "Date", "insert_after": ULR_FIELD},
        ],
    }, update=False)
    position_workspace()


def position_workspace():
    support = frappe.db.get_value("Workspace", {"name": "Support", "public": 1}, "sequence_id")
    if support is None or not frappe.db.exists("Workspace", "Calibration"):
        return
    preceding = frappe.get_all(
        "Workspace",
        filters={"public": 1, "parent_page": ["in", ["", None]], "name": ["!=", "Calibration"],
                 "sequence_id": ["<", support]},
        order_by="sequence_id desc", pluck="sequence_id", limit=1,
    )
    position = (preceding[0] + support) / 2 if preceding else support - 1
    if frappe.db.get_value("Workspace", "Calibration", "sequence_id") != position:
        frappe.db.set_value("Workspace", "Calibration", "sequence_id", position, update_modified=False)
        frappe.clear_document_cache("Workspace", "Calibration")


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
    for action in (SEND, ISSUE, RETURN):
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
            RETURN_TRANSITION,
        ],
    ).insert(ignore_permissions=True)


def add_return_transition():
    if not frappe.db.exists("Workflow", WORKFLOW):
        return
    workflow = frappe.get_doc("Workflow", WORKFLOW)
    if not workflow.is_active or any(row.state == PENDING and row.action == RETURN for row in workflow.transitions):
        return
    if not frappe.db.exists("Workflow Action Master", RETURN):
        frappe.get_doc(doctype="Workflow Action Master", workflow_action_name=RETURN).insert(ignore_permissions=True)
    workflow.append("transitions", RETURN_TRANSITION)
    workflow.save(ignore_permissions=True)
