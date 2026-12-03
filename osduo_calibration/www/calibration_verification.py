import re

import frappe


no_cache = 1


def get_context(context):
    context.no_cache = 1
    token = frappe.form_dict.get("token")
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
        record = frappe.db.get_value(
            "Calibration Certificate",
            {"verification_token": token, "docstatus": ["in", [1, 2]]},
            ["certificate_number", "docstatus"],
            as_dict=True,
        )
        if record:
            context.certificate_number = record.certificate_number
            context.status = "Issued" if record.docstatus == 1 else "Cancelled"
