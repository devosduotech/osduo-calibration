import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from osduo_calibration.calculations import UNITS, decimal_text, decimal_value


class CalibrationMaster(Document):
    @property
    def enabled_for_calibration(self):
        due = self.get("next_due_date")
        return int(bool(due and getdate(due) >= getdate()))

    def require_usable_for_calibration(self):
        if not self.enabled_for_calibration:
            frappe.throw(_("Calibration Master {0} is not usable. Its Next Due Date must be today or later.").format(
                self.master_name
            ))

    def validate(self):
        previous = self.get_doc_before_save()
        if previous and previous.readings and self.readings and previous.unit_system != self.unit_system:
            frappe.throw(_("Clear the saved master readings before changing the unit system."))
        self.legacy_combinations = (
            previous.legacy_combinations if previous and previous.unit_system == self.unit_system else None
        )
        self.validate_reading_rows()

    def validate_reading_rows(self):
        if self.readings and self.unit_system not in UNITS:
            frappe.throw(_("Select a unit system before entering master readings."))
        direct = {}
        for row in self.readings:
            try:
                nominal = decimal_value(row.nominal_size, _("Nominal size"))
                if nominal < 0:
                    raise ValueError("Nominal size must be zero or greater.")
                check_unique(nominal, direct)
                direct[nominal] = decimal_value(row.self_error, _("Self error"), places=14)
            except ValueError as error:
                frappe.throw(_("Master reading {0}: {1}").format(row.idx, str(error)))
        return direct

    def reference_readings(self, *, include_legacy=False):
        direct = self.validate_reading_rows()
        readings = {(nominal, ""): error for nominal, error in direct.items()}
        if include_legacy:
            for sizes in json.loads(self.get("legacy_combinations") or "[]"):
                components = [decimal_value(size, _("Component nominal size")) for size in sizes]
                if all(size in direct for size in components):
                    label = " + ".join(map(decimal_text, components))
                    readings[sum(components), label] = sum(direct[size] for size in components)
        return readings


def check_unique(nominal, used):
    if nominal in used:
        raise ValueError(_("Nominal size {0} is duplicated on this Calibration Master.").format(decimal_text(nominal)))


@frappe.whitelist()
def get_axis_readings(master_name: str, unit_system: str, include_legacy: bool = False):
    master = frappe.get_doc("Calibration Master", master_name)
    master.check_permission("read")
    master.require_usable_for_calibration()
    if master.unit_system and master.unit_system != unit_system:
        frappe.throw(_("The Calibration Master and the axis must use the same unit system."))
    if master.readings:
        if not master.unit_system or master.unit_system not in UNITS:
            frappe.throw(_("Select a valid unit system on the Calibration Master."))
        if not ((master.certificate_number or "").strip() and master.calibration_date and master.next_due_date):
            frappe.throw(_("Complete the master Certificate Number, Calibration Date, and Next Due Date before loading readings."))
    return {
        "serial_number": master.serial_number,
        "certificate_number": master.certificate_number,
        "calibration_date": master.calibration_date,
        "readings": [
            dict(nominal_mm=decimal_text(nominal), self_error_length=decimal_text(error), combination=label,
                 source_calibration_master=master.name)
            for (nominal, label), error in master.reference_readings(include_legacy=include_legacy).items()
        ],
    }
