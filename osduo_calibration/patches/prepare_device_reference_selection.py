from collections import defaultdict

import frappe

from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import instrument_display_values
from osduo_calibration.device_references import CATALOGS


def execute():
    for model in frappe.get_all("Calibration Device Model", fields=["name", "model", "device_type"]):
        for instrument in frappe.get_all(
            "Calibration Instrument", filters={"device_model": model.name}, fields=["name", "oem_serial"],
        ):
            frappe.db.set_value("Calibration Instrument", instrument.name,
                                instrument_display_values(model, instrument.oem_serial), update_modified=False)

    legacy_fields = [field for field, (doctype, _) in CATALOGS.items()
                     if frappe.get_meta(doctype).has_field("device_types")
                     and frappe.get_meta("Calibration Certificate").has_field(field)]
    certificates = frappe.get_all(
        "Calibration Certificate", fields=["customer_instrument", "device_type", "docstatus", *legacy_fields],
    )
    issued_instruments = {row.customer_instrument for row in certificates if row.customer_instrument and row.docstatus in (1, 2)}
    for instrument in issued_instruments:
        frappe.db.set_value("Calibration Instrument", instrument, {"has_issued_certificate": 1, "baseline_locked": 1},
                            update_modified=False)

    for field, (doctype, _) in CATALOGS.items():
        if field not in legacy_fields:
            # Direct upgrades use the successor patch to infer Device Type defaults.
            continue
        observed = defaultdict(set)
        for row in certificates:
            if row.device_type and row.get(field):
                observed[row.get(field)].add(row.device_type)
        for name, devices in observed.items():
            if not frappe.db.exists(doctype, name):
                continue
            reference = frappe.get_doc(doctype, name)
            if not reference.device_types:
                for device in sorted(devices):
                    if frappe.db.exists("Calibration Device Type", device):
                        reference.append("device_types", {"device_type": device})
                reference.save(ignore_permissions=True)
