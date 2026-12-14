import frappe
from frappe import _
from frappe.model.document import Document

from osduo_calibration.calculations import decimal_value, mpe_values


class CalibrationDeviceModel(Document):
    def on_update(self):
        previous = self.get_doc_before_save()
        if not previous or (previous.model, previous.device_type) == (self.model, self.device_type):
            return
        from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import (
            instrument_display_values,
        )

        for instrument in frappe.get_all(
            "Calibration Instrument", filters={"device_model": self.name}, fields=["name", "oem_serial"],
        ):
            frappe.db.set_value("Calibration Instrument", instrument.name,
                                instrument_display_values(self, instrument.oem_serial), update_modified=False)

    def validate(self):
        if not self.measuring_axes or self.measuring_axes < 1:
            frappe.throw(_("Measuring Axes must be at least 1."))
        previous = self.get_doc_before_save()
        # Earlier model records had no per-axis settings. Let them remain
        # unconfigured until a lab user can enter the missing information.
        legacy_empty = not self.axis_configurations and (
            self.flags.from_legacy_certificate or (previous and not previous.axis_configurations)
        )
        if not legacy_empty and len(self.axis_configurations) != self.measuring_axes:
            frappe.throw(_("Enter exactly one axis configuration row per Measuring Axis ({0} required).").format(
                self.measuring_axes
            ))
        axes = set()
        for row in self.axis_configurations:
            axis = row.axis_no or row.idx
            if axis in axes or not 1 <= axis <= self.measuring_axes:
                frappe.throw(_("Each configuration row needs a distinct Axis No. from 1 to Measuring Axes."))
            axes.add(axis)
            row.axis_no = axis
            try:
                if row.expanded_uncertainty not in (None, "") and decimal_value(
                    row.expanded_uncertainty, "Expanded uncertainty",
                ) <= 0:
                    raise ValueError(_("Expanded uncertainty must be greater than zero."))
                mpe_values(row)
            except ValueError as error:
                frappe.throw(_("Axis {0}: {1}").format(axis, str(error)))
