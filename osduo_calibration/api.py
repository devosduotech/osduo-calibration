import re
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.utils import get_url

from osduo_calibration.pdf import certificate_pdf, sticker_pdf
from osduo_calibration.pdf_reference import reference_certificate_pdf


@frappe.whitelist()
def download_pdf(name: str, kind: str = "certificate"):
    renderers = {"certificate": certificate_pdf, "certificate-reference": reference_certificate_pdf, "sticker": sticker_pdf}
    if kind not in renderers:
        frappe.throw(_("Choose a certificate, reference preview, or sticker PDF."))
    doc = frappe.get_doc("Calibration Certificate", name)
    doc.check_permission("read")
    doc.check_permission("print")
    if doc.docstatus != 1:
        frappe.throw(_("Only issued certificates can be downloaded."))

    query = urlencode({"token": doc.verification_token})
    verification_url = f"{get_url().rstrip('/')}/calibration-verification?{query}"
    filename = re.sub(r"[^\w.-]", "-", doc.certificate_number)
    frappe.local.response.update(
        filename=f"{filename}-{kind}.pdf",
        filecontent=renderers[kind](doc, verification_url),
        type="pdf",
    )
