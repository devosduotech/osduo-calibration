import re

import frappe


no_cache = 1
sitemap = 0

PUBLIC_FIELDS = (
    "certificate_number", "issuer_name", "ulr_number", "instrument_type",
    "instrument_make", "instrument_model", "oem_serial", "calibration_date",
    "due_date", "customer_name",
)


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
    context.calibration_verification = None
    token = frappe.form_dict.get("token")
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{32}", token):
        record = frappe.db.get_value(
            "Calibration Certificate",
            {"verification_token": token, "docstatus": ["in", [1, 2]]},
            ["docstatus", *PUBLIC_FIELDS],
            as_dict=True,
        )
        if record:
            details = {field: record[field] for field in PUBLIC_FIELDS}
            details["instrument_description"] = " · ".join(
                details[field] for field in ("instrument_type", "instrument_make", "instrument_model") if details[field]
            )
            details["status"] = "Issued" if record["docstatus"] == 1 else "Cancelled"
            context.calibration_verification = details
