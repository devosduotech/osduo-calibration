from html import unescape

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import strip_html


class CalibrationProcedure(Document):
    def validate(self):
        if frappe.db.exists(self.doctype, {
            "procedure_name": self.procedure_name, "docstatus": ["in", [0, 1]], "name": ["!=", self.name],
        }):
            frappe.throw(_("A Draft or Submitted revision already uses this Procedure Reference."))

    def before_submit(self):
        if not unescape(strip_html(self.procedure or "")).strip():
            frappe.throw(_("Enter the full Calibration Procedure before submitting."))

    def before_update_after_submit(self):
        self.validate_controlled_fields()

    def before_cancel(self):
        self.validate_controlled_fields()
        # Certificates keep their original procedure revision as audit evidence.
        # Cancelling a superseded procedure must not cancel those certificates.
        self.ignore_linked_doctypes = ["Calibration Certificate"]

    def validate_controlled_fields(self):
        if any(self.has_value_changed(field) for field in ("procedure_name", "procedure", "naming_series", "amended_from")):
            frappe.throw(_("Submitted calibration procedures cannot be edited. Cancel and amend to create a revision."),
                         frappe.UpdateAfterSubmitError)

    def on_trash(self):
        if self.docstatus != 0:
            frappe.throw(_("Keep submitted and cancelled calibration procedure revisions for traceability."))
