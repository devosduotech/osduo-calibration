import frappe

from osduo_calibration.calculations import GROUPS
from osduo_calibration.measurement_groups import seed_measurement_groups


def execute():
    seed_measurement_groups()
    if not frappe.db.has_column("Calibration Device Model Axis", "measurement_group"):
        return
    for axis in frappe.get_all(
        "Calibration Device Model Axis",
        filters={"measurement_group": ["in", GROUPS], "measurement_group_link": ["is", "not set"]},
        fields=["name", "measurement_group"],
    ):
        frappe.db.set_value("Calibration Device Model Axis", axis.name, "measurement_group_link",
                            axis.measurement_group, update_modified=False)
