import frappe
from frappe import _
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.calculations import UNITS
from osduo_calibration.device_references import (
    ACCREDITATION_FIELDS, AXIS_REFERENCE_FIELDS, UNCERTAINTY_FIELDS, read_device_type, read_reference,
)
from osduo_calibration.measurement_groups import model_group_snapshot


MODEL_MPE_FIELDS = ("mpe_base_um", "mpe_divisor")
MODEL_GROUP_FIELDS = ("measurement_group", "calculation_method", "group_requires_mpe")
MODEL_AXIS_FIELDS = (*MODEL_GROUP_FIELDS, "unit_system", "measuring_range", "least_count", "thermal_expansion",
                     *MODEL_MPE_FIELDS)
MODEL_HEADER_FIELDS = ("device_type", "instrument_type", "instrument_model", "brand", "discipline", "category",
                       "measuring_axes")


def axis_uncertainty(axis, device, unit):
    value = axis.expanded_uncertainty if axis else None
    field = UNCERTAINTY_FIELDS.get(unit)
    return value if value not in (None, "") else device.get(field) if field else None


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


def read_certificate_model(model_name):
    model = frappe.get_doc("Calibration Device Model", model_name)
    model.check_permission("read")
    axes = sorted(model.axis_configurations, key=lambda row: row.axis_no or row.idx)
    if model.measuring_axes not in (1, 2):
        frappe.throw(_("Certificates support one or two measuring axes. The selected Model has Measuring Axes set to {0}.")
                     .format(model.measuring_axes or 0))
    if len(axes) != model.measuring_axes:
        frappe.throw(_("The selected Model has Measuring Axes set to {0}, but the number of configuration rows is {1}.")
                     .format(model.measuring_axes, len(axes)))
    expected = list(range(1, model.measuring_axes + 1))
    if [row.axis_no or row.idx for row in axes] != expected:
        frappe.throw(_("Set the selected Model's Axis No. values to {0}, with each number used once.")
                     .format(", ".join(map(str, expected))))
    for axis in axes:
        axis_no = axis.axis_no or axis.idx
        if axis.unit_system not in UNITS:
            frappe.throw(_("Axis {0} on the selected Model needs a Measuring Unit System of Metric or Inches.")
                         .format(axis_no))
    if not model.brand:
        frappe.throw(_("Set the Make (Brand) on the selected Model."))
    return model, axes, [model_group_snapshot(axis) for axis in axes]


@frappe.whitelist()
def get_certificate_model_setup(model_name: str):
    model, axes, groups = read_certificate_model(model_name)
    device = read_device_type(model.device_type)
    references = {
        field: read_reference(field, device.get(field))
        for field in AXIS_REFERENCE_FIELDS if device.get(field)
    }

    def label(doctype, name, field):
        if name:
            reference = frappe.get_doc(doctype, name)
            reference.check_permission("read")
            return reference.get(field)
        return None

    return {
        "header": {
            "device_type": model.device_type,
            "instrument_type": device.device_type,
            "instrument_model": model.model,
            "brand": model.brand,
            "discipline": label("Calibration Discipline", model.discipline_link, "discipline_name"),
            "category": label("Calibration Device Category", model.category_link, "category_name"),
            "measuring_axes": model.measuring_axes,
        },
        "axes": [
            dict(axis_number=row.axis_no or row.idx, calibration_range=row.measuring_range,
                 uncertainty_um=axis_uncertainty(row, device, row.unit_system),
                 **{field: row.get(field) for field in MODEL_AXIS_FIELDS if field not in MODEL_GROUP_FIELDS}, **group)
            for row, group in zip(axes, groups)
        ],
        "accreditation": {field: device.get(field) for field in ACCREDITATION_FIELDS},
        "references": references,
    }
