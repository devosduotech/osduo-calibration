import frappe


def execute():
    certificate = frappe.qb.DocType("Calibration Certificate")
    # These are the issuer details printed by the baseline release, not defaults
    # for new certificates. Do not infer sales links or replace QR tokens.
    (
        frappe.qb.update(certificate)
        .set(certificate.issuer_name, "TRIMASTER METROLOGY LLP")
        .set(certificate.issuer_address, "202 Vasudha Equinox, Old Mumbai-Pune Highway, Bopodi, Pune 411003")
        .where(certificate.docstatus.isin([1, 2]))
        .where(certificate.issuer_name.isnull() | (certificate.issuer_name == ""))
        .run()
    )
