import frappe
from frappe import _
from frappe.model.document import Document

from osduo_calibration.calculations import MAX_AXES, decimal_text, decimal_value, mpe_values
from osduo_calibration.model_groups import model_studies
from osduo_calibration.repeatability import model_repeatability_plan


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
        if not 1 <= (self.measuring_axes or 0) <= MAX_AXES:
            frappe.throw(_("Measuring Axes must be between 1 and {0}.").format(MAX_AXES))
        previous = self.get_doc_before_save()
        # Earlier model records had no per-axis settings. Let them remain
        # unconfigured until a lab user can enter the missing information.
        legacy_empty = not self.axis_configurations and (
            self.flags.from_legacy_certificate or (previous and not previous.axis_configurations)
        )
        if legacy_empty:
            if any(self.get(f"axis_{axis}_nominal_sizes") for axis in range(1, MAX_AXES + 1)):
                frappe.throw(_("Configure the measuring axes before adding nominal sizes."))
            return
        for row in self.axis_configurations:
            axis = row.axis_no or row.idx
            row.axis_no = axis
            try:
                if row.expanded_uncertainty not in (None, "") and decimal_value(
                    row.expanded_uncertainty, "Expanded uncertainty",
                ) <= 0:
                    raise ValueError(_("Expanded uncertainty must be greater than zero."))
                mpe_values(row)
            except ValueError as error:
                frappe.throw(_("Axis {0}: {1}").format(axis, str(error)))

        if any(self.get(f"axis_{axis}_nominal_sizes") for axis in range(self.measuring_axes + 1, MAX_AXES + 1)):
            frappe.throw(_("Configure this axis before adding nominal sizes."))
        try:
            studies = list(model_studies(self))
        except ValueError as error:
            frappe.throw(str(error))
        for _slot, setup, points in studies:
            axis = setup.axis_no
            sizes = set()
            for row in points:
                try:
                    size = decimal_value(row.nominal_size, _("Nominal size"))
                    if size < 0 or size in sizes:
                        raise ValueError(_("Nominal sizes must be nonnegative and unique per axis and measurement group."))
                except ValueError as error:
                    frappe.throw(_("Axis {0}, nominal size row {1}: {2}").format(axis, row.idx, error))
                sizes.add(size)
                row.nominal_size = decimal_text(size)
        try:
            model_repeatability_plan(self, self.measuring_axes)
        except ValueError as error:
            frappe.throw(str(error))
