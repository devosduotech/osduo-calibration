import frappe
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.device_catalog import legacy_model_values


def execute():
    doctype = "Calibration Certificate"
    fields = ["name", "docstatus", "instrument_type", "instrument_model", "brand", "discipline", "category",
              "measuring_range", "least_count", "thermal_expansion", "measuring_axes", "device_model"]
    for doc in frappe.get_all(doctype, fields=fields):
        if doc.device_model or not all(
            (value or "").strip() for value in (doc.instrument_type, doc.instrument_model, doc.measuring_range)
        ) or (doc.measuring_axes or 1) not in (1, 2):
            continue
        title = sanitize_html(doc.instrument_type)
        device = frappe.db.get_value("Calibration Device Type", {"device_type": title}, "name")
        if not device:
            device = frappe.get_doc(doctype="Calibration Device Type", device_type=title).insert(ignore_permissions=True).name
        values = legacy_model_values(doc, device)
        model = frappe.db.get_value("Calibration Device Model", values, "name")
        if not model:
            legacy_model = frappe.get_doc({"doctype": "Calibration Device Model", **values})
            legacy_model.flags.from_legacy_certificate = True
            model = legacy_model.insert(ignore_permissions=True).name
        if doc.docstatus == 0:
            frappe.db.set_value(doctype, doc.name, {"device_type": device, "device_model": model}, update_modified=False)
