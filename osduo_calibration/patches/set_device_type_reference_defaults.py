from collections import defaultdict

import frappe

from osduo_calibration.device_references import CATALOGS


def execute():
    devices = {row.name: row for row in frappe.get_all("Calibration Device Type", fields=["name", *CATALOGS])}
    certificates = frappe.get_all(
        "Calibration Certificate", filters={"device_type": ["is", "set"]}, fields=["device_type", *CATALOGS],
    )
    for field, (doctype, _) in CATALOGS.items():
        valid = set(frappe.get_all(doctype, pluck="name"))
        assigned, observed = defaultdict(set), defaultdict(set)
        for row in frappe.get_all(
            "Calibration Device Applicability",
            filters={"parenttype": doctype, "parentfield": "device_types"},
            fields=["device_type", "parent"],
        ):
            if row.parent in valid:
                assigned[row.device_type].add(row.parent)
        for row in certificates:
            if row.get(field) in valid:
                observed[row.device_type].add(row.get(field))
        for name, device in devices.items():
            candidates = assigned[name] or observed[name]
            if not device.get(field) and len(candidates) == 1:
                frappe.db.set_value("Calibration Device Type", name, field, next(iter(candidates)),
                                    update_modified=False)
