import frappe
from frappe.utils.html_utils import sanitize_html


def execute():
    for old, link, catalog, title in (
        ("calibration_discipline", "discipline_link", "Calibration Discipline", "discipline_name"),
        ("category", "category_link", "Calibration Device Category", "category_name"),
    ):
        for row in frappe.get_all("Calibration Device Model", fields=["name", old, link]):
            label = sanitize_html((row.get(old) or "").strip())
            if row.get(link) or not label:
                continue
            name = frappe.db.get_value(catalog, {title: label}, "name")
            if not name:
                name = frappe.get_doc({"doctype": catalog, title: label}).insert(ignore_permissions=True).name
            frappe.db.set_value("Calibration Device Model", row.name, link, name, update_modified=False)
    move_open_certificate_ranges()


def move_open_certificate_ranges():
    # One stored header value can be assigned unambiguously only on a
    # single-axis certificate. Never infer a shared range for multiple axes.
    specs = ("measuring_range", "least_count", "thermal_expansion")
    for doc in frappe.get_all(
        "Calibration Certificate", filters={"docstatus": 0, "measuring_axes": 1},
        fields=["name", "calibration_range", *specs],
    ):
        axes = frappe.get_all(
            "Calibration Result", filters={"parent": doc.name, "parenttype": "Calibration Certificate",
                                           "parentfield": "results", "docstatus": 0},
            fields=["name", "calibration_range", *specs],
        )
        if len(axes) != 1:
            continue
        axis = axes[0]
        updates = {field: doc.get(field) for field in specs if not axis.get(field) and doc.get(field)}
        if not axis.calibration_range:
            calibration_range = doc.calibration_range or axis.measuring_range or doc.measuring_range
            if calibration_range:
                updates["calibration_range"] = calibration_range
        if updates:
            frappe.db.set_value("Calibration Result", axis.name, updates, update_modified=False)
