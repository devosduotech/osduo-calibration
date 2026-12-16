import frappe
from frappe import _
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.calculations import MAX_AXES, UNITS, physical_axis
from osduo_calibration.device_references import (
    ACCREDITATION_FIELDS, AXIS_REFERENCE_FIELDS, read_device_type, read_reference,
)
from osduo_calibration.measurement_groups import model_group_snapshot
from osduo_calibration.model_groups import model_studies
from osduo_calibration.repeatability import model_repeatability_plan


MODEL_MPE_FIELDS = ("mpe_base_um", "mpe_divisor")
MODEL_GROUP_FIELDS = ("measurement_group", "calculation_method", "group_requires_mpe")
MODEL_AXIS_FIELDS = (*MODEL_GROUP_FIELDS, "unit_system", "measuring_range", "least_count", "thermal_expansion",
                     *MODEL_MPE_FIELDS)
MODEL_HEADER_FIELDS = ("device_type", "instrument_type", "instrument_model", "brand", "discipline", "category",
                       "measuring_axes")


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
    if not 1 <= (model.measuring_axes or 0) <= MAX_AXES:
        frappe.throw(_("Certificates support between 1 and {0} measuring axes.").format(MAX_AXES))
    try:
        studies = list(model_studies(model))
    except ValueError as error:
        frappe.throw(str(error))
    for _slot, axis, _points in studies:
        axis_no = axis.axis_no or axis.idx
        if axis.unit_system not in UNITS:
            frappe.throw(_("Axis {0} on the selected Model needs a Measuring Unit System of Metric or Inches.")
                         .format(axis_no))
    if not model.brand:
        frappe.throw(_("Set the Make (Brand) on the selected Model."))
    return model, studies, [model_group_snapshot(axis) for _, axis, _ in studies]


@frappe.whitelist()
def get_certificate_model_setup(model_name: str):
    model, studies, groups = read_certificate_model(model_name)
    grouped = len(studies) > model.measuring_axes
    try:
        repeatability = model_repeatability_plan(model, model.measuring_axes)
    except ValueError as error:
        frappe.throw(str(error))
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
        "repeatability": repeatability,
        "nominal_sizes": {
            slot: [point.nominal_size for point in points] for slot, _, points in studies
        },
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
            dict(axis_number=slot, physical_axis_no=physical_axis(slot) if grouped else None,
                 measurement_group_link=row.measurement_group_link if grouped else None, calibration_range=row.measuring_range,
                 uncertainty_um=row.expanded_uncertainty or None,
                 **{field: row.get(field) for field in MODEL_AXIS_FIELDS if field not in MODEL_GROUP_FIELDS}, **group)
            for (slot, row, _), group in zip(studies, groups)
        ],
        "accreditation": {field: device.get(field) for field in ACCREDITATION_FIELDS},
        "references": references,
    }
