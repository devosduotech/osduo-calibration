import frappe
from frappe import _

from osduo_calibration.calculations import GROUPS, METRIC, UNITS, legacy_self_error_in_length, reading_values
from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import READINGS_BY_AXIS
from osduo_calibration.workflow import DOCTYPE, DRAFT, PENDING


def execute():
    for name in frappe.get_all(DOCTYPE, filters={"docstatus": 0}, pluck="name"):
        doc = frappe.get_doc(DOCTYPE, name)
        axes = {row.axis_number or row.idx: row for row in doc.results}
        for axis, table in READINGS_BY_AXIS.items():
            setup = axes.get(axis)
            for row in doc.get(table):
                if row.self_error_length not in (None, "") or row.self_error_um in (None, ""):
                    continue
                group = row.measurement_group or (setup.measurement_group if setup else None)
                if group not in GROUPS:
                    continue
                units = (setup.unit_system if setup else None) or METRIC
                try:
                    row.self_error_length = legacy_self_error_in_length(row.self_error_um, group, units)
                except ValueError:
                    continue
                values = {"self_error_length": row.self_error_length}
                try:
                    _position, average, deviation = reading_values(row, group, units)
                except ValueError:
                    pass  # Preserve the converted input even if the row is unfinished.
                else:
                    values.update(average_mm=float(average) if average is not None else 0,
                                  deviation_length=float(deviation / UNITS[units][2]))
                frappe.db.set_value(row.doctype, row.name, values, update_modified=False)
        if doc.workflow_state == PENDING and any(not row.reference_standard for row in doc.results):
            frappe.db.set_value(DOCTYPE, name, "workflow_state", DRAFT)
            for action in frappe.get_all(
                "Workflow Action",
                filters={"reference_doctype": DOCTYPE, "reference_name": name,
                         "workflow_state": PENDING, "status": "Open"},
                pluck="name",
            ):
                frappe.delete_doc("Workflow Action", action, ignore_permissions=True)
            doc.add_comment(
                "Info", _("Returned to Draft to review reading units and select a reference standard for each axis."),
            )
