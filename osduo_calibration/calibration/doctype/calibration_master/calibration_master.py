import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from osduo_calibration.calculations import UNITS, decimal_value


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
        self.validate_reading_rows()

    def validate_reading_rows(self):
        if self.readings and self.unit_system not in UNITS:
            frappe.throw(_("Select a unit system before entering master readings."))
        direct = {}
        combined = []
        for row in self.readings:
            if row.is_combination:
                combined.append(row)
                continue
            try:
                nominal = decimal_value(row.nominal_size, _("Nominal size"))
                if nominal < 0:
                    raise ValueError("Nominal size must be zero or greater.")
                check_unique(nominal, direct)
                direct[nominal] = decimal_value(row.self_error, _("Calibrated self-error"), places=14)
                row.combination = row.component_sizes = None
            except ValueError as error:
                frappe.throw(_("Master reading {0}: {1}").format(row.idx, str(error)))
        used = set(direct)
        for row in combined:
            try:
                components = parse_components(row.component_sizes)
                if any(size not in direct for size in components):
                    raise ValueError(_("Select only existing direct readings on this master as components."))
                nominal = sum(components)
                check_unique(nominal, used)
                error = sum(direct[size] for size in components)
                row.nominal_size = decimal_text(decimal_value(decimal_text(nominal), _("Combined nominal size")))
                row.self_error = decimal_text(decimal_value(decimal_text(error), _("Combined self-error"), places=14))
                sizes = [decimal_text(size) for size in components]
                row.component_sizes = json.dumps(sizes)
                row.combination = " + ".join(sizes)
                used.add(nominal)
            except ValueError as error:
                frappe.throw(_("Master reading {0}: {1}").format(row.idx, str(error)))


def parse_components(value):
    try:
        sizes = json.loads(value or "[]")
    except (ValueError, TypeError):
        sizes = []
    if not isinstance(sizes, list) or len(sizes) < 2:
        raise ValueError(_("Select at least two distinct direct readings for the combination."))
    parsed = [decimal_value(size, _("Component nominal size")) for size in sizes]
    if len(set(parsed)) != len(parsed):
        raise ValueError(_("Select at least two distinct direct readings for the combination."))
    return sorted(parsed)


def check_unique(nominal, used):
    if nominal in used:
        raise ValueError(_("Nominal size {0} is duplicated on this Calibration Master.").format(decimal_text(nominal)))


def decimal_text(number):
    return format(number.normalize(), "f") if number else "0"


@frappe.whitelist()
def get_axis_readings(master_name: str, unit_system: str):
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
        master.validate_reading_rows()
    return {
        "certificate_number": master.certificate_number,
        "calibration_date": master.calibration_date,
        "readings": [
            dict(nominal_mm=row.nominal_size, self_error_length=row.self_error, combination=row.combination,
                 source_calibration_master=master.name)
            for row in master.readings
        ],
    }
