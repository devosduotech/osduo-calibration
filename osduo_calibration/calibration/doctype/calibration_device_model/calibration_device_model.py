import frappe
from frappe import _
from frappe.model.document import Document


class CalibrationDeviceModel(Document):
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
