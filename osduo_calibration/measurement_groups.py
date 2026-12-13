import frappe
from frappe import _

from osduo_calibration.calculations import GROUPS, HEIGHT, LENGTH_METHOD, SQUARENESS, SQUARENESS_METHOD


DOCTYPE = "Calibration Measurement Group"


def seed_measurement_groups():
    for label in GROUPS:
        if not frappe.db.exists(DOCTYPE, label):
            frappe.get_doc(
                doctype=DOCTYPE, group_name=label,
                calculation_method=SQUARENESS_METHOD if label == SQUARENESS else LENGTH_METHOD,
                requires_mpe=int(label in (HEIGHT, SQUARENESS)),
            ).insert(ignore_permissions=True)


def model_group_snapshot(axis):
    link = axis.measurement_group_link
    if not link:
        frappe.throw(_("Select a Measurement Group for Axis {0} on the Model.").format(axis.axis_no or axis.idx))
    group = frappe.get_doc(DOCTYPE, link)
    group.check_permission("read")
    if group.disabled:
        frappe.throw(_("Select an enabled Measurement Group for Axis {0} on the Model.").format(axis.axis_no or axis.idx))
    return dict(measurement_group=group.group_name, calculation_method=group.calculation_method,
                group_requires_mpe=group.requires_mpe)
