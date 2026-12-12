import frappe
from frappe import _
from frappe.model.document import Document

from osduo_calibration.calculations import UNITS, decimal_value


class CalibrationMaster(Document):
    def validate(self):
        previous = self.get_doc_before_save()
        if previous and previous.readings and self.readings and previous.unit_system != self.unit_system:
            frappe.throw(_("Clear the saved master readings before changing the unit system."))
        if self.readings and self.unit_system not in UNITS:
            frappe.throw(_("Select a unit system before entering master readings."))
        for row in self.readings:
            try:
                if decimal_value(row.nominal_size, "Nominal size") < 0:
                    raise ValueError("Nominal size must be zero or greater.")
                decimal_value(row.self_error, "Calibrated self-error", places=14)
            except ValueError as error:
                frappe.throw(_("Master reading {0}: {1}").format(row.idx, str(error)))
