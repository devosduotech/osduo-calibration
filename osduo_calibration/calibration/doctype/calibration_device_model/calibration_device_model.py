import frappe
from frappe import _
from frappe.model.document import Document


class CalibrationDeviceModel(Document):
    def validate(self):
        if self.measuring_axes not in (1, 2):
            frappe.throw(_("Enter one or two measuring axes."))
