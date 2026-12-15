import re

import frappe


no_cache = 1
sitemap = 0


def prevent_caching(request, response):
    if request.path.strip("/") in (
        "calibration-verification",
        "calibration-verification.html",
        "api/method/osduo_calibration.api.download_pdf",
        "api/v1/method/osduo_calibration.api.download_pdf",
        "api/v2/method/osduo_calibration.api.download_pdf",
    ):
        response.headers["Cache-Control"] = "no-store"


def get_context(context):
    context.no_cache = 1
    token = frappe.form_dict.get("token")
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
        record = frappe.db.get_value(
            "Calibration Certificate",
            {"verification_token": token, "docstatus": ["in", [1, 2]]},
            ["certificate_number", "docstatus", "issuer_name"],
            as_dict=True,
        )
        if record:
            context.certificate_number = record.certificate_number
            context.issuer_name = record.issuer_name
            context.status = "Issued" if record.docstatus == 1 else "Cancelled"
