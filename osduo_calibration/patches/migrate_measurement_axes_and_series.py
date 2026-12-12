import frappe
from frappe import _

from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import (
    READINGS_BY_AXIS, map_legacy_axes,
)
from osduo_calibration.workflow import DOCTYPE, DRAFT, PENDING


def execute():
    for name in frappe.get_all(DOCTYPE, filters={"docstatus": 0}, pluck="name"):
        doc = frappe.get_doc(DOCTYPE, name)
        if any(row.axis_number for row in doc.results):
            continue
        if map_legacy_axes(doc):
            frappe.db.set_value(DOCTYPE, name, "measuring_axes", doc.measuring_axes, update_modified=False)
            for row in doc.results:
                frappe.db.set_value(row.doctype, row.name, "axis_number", row.axis_number, update_modified=False)
            for table in READINGS_BY_AXIS.values():
                for row in doc.get(table):
                    frappe.db.set_value(row.doctype, row.name, {
                        "parentfield": table, "idx": row.idx, "measurement_group": None,
                    }, update_modified=False)
        changes = {"certificate_number": None}
        if doc.workflow_state == PENDING:
            changes["workflow_state"] = DRAFT
            for action in frappe.get_all(
                "Workflow Action",
                filters={"reference_doctype": DOCTYPE, "reference_name": name,
                         "workflow_state": PENDING, "status": "Open"},
                pluck="name",
            ):
                frappe.delete_doc("Workflow Action", action, ignore_permissions=True)
            doc.add_comment("Info", _("Returned to Draft for review of measurement axes and naming series."))
        frappe.db.set_value(DOCTYPE, name, changes)
