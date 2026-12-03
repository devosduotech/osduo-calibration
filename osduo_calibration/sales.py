import frappe

from osduo_calibration.workflow import DOCTYPE


def cancel_linked_certificates(doc, method=None):
    """Cancel issued certificates before Frappe checks the sales document's backlinks."""
    field = {"Sales Order": "sales_order", "Sales Invoice": "sales_invoice"}[doc.doctype]
    certificate = frappe.qb.DocType(DOCTYPE)
    names = (
        frappe.qb.from_(certificate)
        .select(certificate.name)
        .where((certificate[field] == doc.name) & (certificate.docstatus == 1))
        .orderby(certificate.name)
        .for_update()
        .run(pluck=True)
    )
    for name in names:
        linked = frappe.get_doc(DOCTYPE, name, for_update=True)
        # The caller already has permission to cancel the sales document. Do not
        # grant that user any independent permission on calibration certificates.
        linked.flags.ignore_permissions = True
        linked.cancel()
