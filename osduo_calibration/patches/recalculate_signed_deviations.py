import frappe
from frappe import _

from osduo_calibration.calculations import GROUPS, METRIC, SQUARENESS, UNITS, reading_values, summary
from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import READINGS_BY_AXIS
from osduo_calibration.workflow import DOCTYPE, DRAFT, PENDING


def execute():
    for name in frappe.get_all(DOCTYPE, filters={"docstatus": 0, "signed_deviation": 0}, pluck="name"):
        doc = frappe.get_doc(DOCTYPE, name)
        review_needed = False
        for setup in doc.results:
            fieldname = READINGS_BY_AXIS.get(setup.axis_number or setup.idx)
            units = setup.unit_system or METRIC
            group = setup.measurement_group
            if not fieldname or units not in UNITS or group not in GROUPS:
                continue
            rows = doc.get(fieldname)
            review_needed |= bool(rows) and group != SQUARENESS
            deviations = []
            for row in rows:
                try:
                    _position, average, deviation = reading_values(row, group, units)
                except ValueError:
                    continue  # Leave incomplete input for the engineer to review.
                deviations.append(deviation)
                frappe.db.set_value(row.doctype, row.name, {
                    "average_mm": float(average) if average is not None else 0,
                    "deviation_length": float(deviation / UNITS[units][2]),
                    "deviation_um": float(deviation),
                }, update_modified=False)
            if deviations:
                minimum, maximum, span = summary(deviations)
                frappe.db.set_value(setup.doctype, setup.name, {
                    "minimum_um": float(minimum), "maximum_um": float(maximum), "span_um": float(span),
                }, update_modified=False)

        changes = {"signed_deviation": 1}
        if doc.workflow_state == PENDING and review_needed:
            changes["workflow_state"] = DRAFT
            for action in frappe.get_all(
                "Workflow Action",
                filters={"reference_doctype": DOCTYPE, "reference_name": name,
                         "workflow_state": PENDING, "status": "Open"}, pluck="name",
            ):
                frappe.delete_doc("Workflow Action", action, ignore_permissions=True)
            doc.add_comment("Info", _("Returned to Draft to review self errors and recalculated signed deviations."))
        frappe.db.set_value(DOCTYPE, name, changes)
