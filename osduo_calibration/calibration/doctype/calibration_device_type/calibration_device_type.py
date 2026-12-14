import frappe
from frappe import _
from frappe.model.document import Document

from osduo_calibration.calculations import decimal_value


class CalibrationDeviceType(Document):
    def validate(self):
        if (self.calibration_procedure and self.has_value_changed("calibration_procedure")
                and frappe.db.get_value("Calibration Procedure", self.calibration_procedure, "docstatus") != 1):
            frappe.throw(_("Select a submitted Calibration Procedure."))
        self.ulr_number = (self.ulr_number or "").strip() or None
        self.cc_number = (self.cc_number or "").strip() or None
        if bool(self.ulr_number) != bool(self.ulr_valid_till):
            frappe.throw(_("Set both the Calibration ULR Number and its validity date, or leave both blank."))
        if self.nabl_logo and not self.cc_number:
            frappe.throw(_("Set the CC Number before uploading the NABL accreditation symbol."))
        for field, label in (("expanded_uncertainty_um", _("Expanded Uncertainty (µm)")),
                             ("expanded_uncertainty_uin", _("Expanded Uncertainty (µin)"))):
            value = self.get(field)
            if value not in (None, ""):
                try:
                    if decimal_value(value, label) <= 0:
                        raise ValueError(_("{0} must be greater than zero.").format(label))
                except ValueError as error:
                    frappe.throw(str(error))
