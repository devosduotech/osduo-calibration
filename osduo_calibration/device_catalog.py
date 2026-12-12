import frappe
from frappe.utils.html_utils import sanitize_html


def legacy_model_values(doc, device):
    return {
        "model": sanitize_html(doc.instrument_model),
        "device_type": device,
        "brand": doc.brand or "",
        "calibration_discipline": sanitize_html(doc.discipline or ""),
        "category": sanitize_html(doc.category or ""),
        "measuring_range": sanitize_html(doc.measuring_range),
        "least_count": sanitize_html(doc.least_count or ""),
        "thermal_expansion": sanitize_html(doc.thermal_expansion or ""),
        "measuring_axes": doc.measuring_axes or 1,
    }


def find_legacy_model(doc):
    if not (doc.instrument_type and doc.instrument_model and doc.measuring_range):
        return None
    device = frappe.db.get_value("Calibration Device Type", {"device_type": sanitize_html(doc.instrument_type)}, "name")
    if device:
        return frappe.db.get_value("Calibration Device Model", legacy_model_values(doc, device), "name")
