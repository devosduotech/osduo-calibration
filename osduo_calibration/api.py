import re

import frappe
from frappe import _

from osduo_calibration.pdf import certificate_pdf, sticker_pdf
from osduo_calibration.print_formats import company_print_format, render_print_format, verification_url


@frappe.whitelist()
def download_pdf(name: str, kind: str = "certificate"):
    if kind == "certificate-reference":
        kind = "certificate"  # Existing preview URLs now serve the standard layout.
    renderers = {"certificate": certificate_pdf, "sticker": sticker_pdf}
    if kind not in renderers:
        frappe.throw(_("Choose a certificate or sticker PDF."))
    doc = frappe.get_doc("Calibration Certificate", name)
    doc.check_permission("read")
    doc.check_permission("print")
    if doc.docstatus != 1:
        frappe.throw(_("Only issued certificates can be downloaded."))

    print_format = company_print_format(doc.company, kind)
    pdf = (render_print_format(doc, kind, print_format) if print_format
           else renderers[kind](doc, verification_url(doc)))
    filename = re.sub(r"[^\w.-]", "-", doc.certificate_number)
    frappe.local.response.update(
        filename=f"{filename}-{kind}.pdf",
        filecontent=pdf,
        type="pdf",
    )
