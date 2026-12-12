import frappe

from osduo_calibration.install import add_return_transition


def execute():
    for row in frappe.get_all(
        "Calibration Device Model Axis", filters={"axis_no": ["in", [None, 0]]}, fields=["name", "idx"]
    ):
        frappe.db.set_value("Calibration Device Model Axis", row.name, "axis_no", row.idx, update_modified=False)
    add_return_transition()
