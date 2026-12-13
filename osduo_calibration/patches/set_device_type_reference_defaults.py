from collections import defaultdict

import frappe
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.device_references import CATALOGS, LEGACY_LABELS


def execute():
    devices = {row.name: row for row in frappe.get_all("Calibration Device Type", fields=["name", *CATALOGS])}
    certificate = "Calibration Certificate"
    legacy_links = [field for field in CATALOGS if frappe.db.has_column(certificate, field)]
    certificates = frappe.get_all(certificate, filters={"device_type": ["is", "set"]},
                                  fields=["device_type", *legacy_links, *LEGACY_LABELS.values()])
    for field, (doctype, title_field) in CATALOGS.items():
        catalog = {row.get(title_field): row.name for row in frappe.get_all(doctype, fields=["name", title_field])}
        valid = set(catalog.values())
        assigned, observed = defaultdict(set), defaultdict(set)
        for row in frappe.get_all(
            "Calibration Device Applicability",
            filters={"parenttype": doctype, "parentfield": "device_types"},
            fields=["device_type", "parent"],
        ):
            if row.parent in valid:
                assigned[row.device_type].add(row.parent)
        for row in certificates:
            label = row.get(LEGACY_LABELS[field])
            name = row.get(field) if row.get(field) in valid else catalog.get(sanitize_html(label)) if label else None
            if name:
                observed[row.device_type].add(name)
        for name, device in devices.items():
            candidates = assigned[name] or observed[name]
            if not device.get(field) and len(candidates) == 1:
                frappe.db.set_value("Calibration Device Type", name, field, next(iter(candidates)),
                                    update_modified=False)
