import frappe
from frappe import _
from frappe.model.document import Document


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
