import json
from base64 import b64encode
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import get_url, strip_html
from reportlab.graphics import renderSVG

from osduo_calibration.calculations import GROUPS, physical_axis
from osduo_calibration.pdf import (
    BOLD, FONT_DIR, REGULAR, REPORT_CAPTION_PT, REPORT_SECTION_PT, REPORT_TEXT_PT, REPORT_TITLE_PT,
    STICKER_ADDRESS_PT, STICKER_TEXT_PT, STICKER_TITLE_PT, DeviationPlot, RepeatabilityPlot,
    axis_label, axis_measurement_data, compact_issuer_address, pdf_date, procedure_caption, qr_widget, reference_table,
    repeatability_report_data, result_text,
)
from osduo_calibration.workflow import DOCTYPE


FORMATS = {
    "certificate": ("osduo_certificate_print_format", "Calibration Certificate Print Format",
                    "OSDuo Calibration A4 Starter", "calibration_a4.html"),
    "sticker": ("osduo_sticker_print_format", "Calibration Sticker Print Format",
                "OSDuo Calibration Sticker Starter", "calibration_sticker.html"),
}


def ensure_print_formats():
    filters = json.dumps([
        ["Print Format", "doc_type", "=", DOCTYPE],
        ["Print Format", "disabled", "=", 0],
        ["Print Format", "raw_printing", "=", 0],
    ])
    insert_after = "default_letter_head"
    fields = []
    for fieldname, label, name, template in FORMATS.values():
        fields.append(dict(fieldname=fieldname, label=label, fieldtype="Link", options="Print Format",
                           insert_after=insert_after, link_filters=filters,
                           description="Leave blank to use the built-in OSDuo PDF."))
        insert_after = fieldname
        # Non-standard records are intentionally editable in Desk. Do not
        # overwrite site customizations when migrating or reinstalling.
        if not frappe.db.exists("Print Format", name):
            html = Path(__file__).with_name("templates").joinpath("print_formats", template).read_text(encoding="utf-8")
            frappe.get_doc(doctype="Print Format", name=name, doc_type=DOCTYPE, print_format_for="DocType",
                           module="Calibration", standard="No", custom_format=1, print_format_type="Jinja",
                           html=html).insert(ignore_permissions=True)
    create_custom_fields({"Company": fields}, update=False)


def validate_format(name):
    if name:
        fmt = frappe.get_doc("Print Format", name)
        if (fmt.doc_type != DOCTYPE or fmt.print_format_for != "DocType" or fmt.disabled
                or fmt.raw_printing or fmt.print_format_type == "JS" or fmt.print_format_builder_beta):
            frappe.throw(_("Choose an enabled Calibration Certificate PDF Print Format (Jinja or classic Builder)."))
    return name


def validate_company_formats(doc, method=None):
    for fieldname, *_settings in FORMATS.values():
        validate_format(doc.get(fieldname))


def company_print_format(company, kind):
    fieldname = FORMATS[kind][0]
    return validate_format(frappe.db.get_value("Company", company, fieldname))


def render_print_format(doc, kind, name):
    # wkhtmltopdf's explicit dimensions take precedence over the named
    # page size. It does not accept "Custom" as a --page-size value.
    page = ({"page-size": "A4", "page-width": "87mm", "page-height": "46mm",
             **{f"margin-{side}": "0mm" for side in ("top", "right", "bottom", "left")}}
            if kind == "sticker" else {"page-size": "A4"})
    original = frappe.local.form_dict
    try:
        # Do not let request-level Print Settings, Letter Head or generator
        # parameters change the official download.
        frappe.local.form_dict = frappe._dict()
        return frappe.get_print(DOCTYPE, doc.name, print_format=name, no_letterhead=1, as_pdf=True, pdf_options=page)
    finally:
        frappe.local.form_dict = original


def verification_url(doc):
    query = urlencode({"token": doc.verification_token})
    return f"{get_url().rstrip('/')}/calibration-verification?{query}"


@lru_cache(maxsize=3)
def inter_font_rule(font, family, weight):
    encoded = b64encode((FONT_DIR / f"{font}.ttf").read_bytes()).decode("ascii")
    return (
        f'@font-face {{font-family:"{family}";font-weight:{weight};'
        f'src:url("data:font/ttf;base64,{encoded}") format("truetype");}}'
    )


def svg_image(drawing, *, include_font=False):
    svg = renderSVG.drawToString(drawing)
    if include_font:
        # An SVG used as an <img> cannot inherit the surrounding page's @font-face.
        style = inter_font_rule(REGULAR, REGULAR, 400)
        svg = svg.replace("</svg>", f"<style>{style}</style></svg>", 1)
    return "data:image/svg+xml;base64," + b64encode(svg.encode()).decode()


def calibration_print_data(name, kind="certificate"):
    """Template data from the saved certificate, not the unsaved print preview."""
    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission("read")
    doc.check_permission("print")
    if doc.docstatus != 1:
        return None

    url = verification_url(doc)
    data = dict(
        verification_url=url, qr_image=svg_image(qr_widget(url, 96)),
        calibration_date=pdf_date(doc.calibration_date), issue_date=pdf_date(doc.issue_date),
        due_date=pdf_date(doc.due_date), ulr_valid_till=pdf_date(doc.ulr_valid_till),
        font_css=inter_font_rule(REGULAR, "OSDuo Inter", 400) + inter_font_rule(BOLD, "OSDuo Inter", 700),
        typography={
            "report_text": REPORT_TEXT_PT, "report_section": REPORT_SECTION_PT, "report_title": REPORT_TITLE_PT,
            "report_caption": REPORT_CAPTION_PT, "sticker_text": STICKER_TEXT_PT, "sticker_title": STICKER_TITLE_PT,
            "sticker_address": STICKER_ADDRESS_PT,
        },
    )
    if kind == "sticker":
        data["issuer_address"] = compact_issuer_address(doc.issuer_address)
        return data

    current = bool(doc.report_precision_v2)
    metrology = bool(doc.metrology_precision)
    error_v2 = bool(doc.error_display_precision_v2)
    data.update(
        notes=strip_html(doc.report_notes or ""),
        traceability=reference_table(doc, current, build_table=lambda headers, rows, widths: dict(headers=headers, rows=rows)),
        axes=[],
    )
    results = sorted(doc.results, key=lambda row: (
        physical_axis(row.axis_number), row.axis_number or GROUPS.index(row.measurement_group),
    ))
    for result in results:
        specs, readings, headers, rows, _widths = axis_measurement_data(doc, result, current, metrology)
        mpe, minimum, maximum, span, uncertainty = result_text(result, current, metrology, error_display_v2=error_v2)
        data["axes"].append(dict(
            label=axis_label(result), specs=specs, headers=headers, rows=rows,
            procedure=procedure_caption(result) or doc.procedure_reference,
            standard=result.standard_name_snapshot or doc.reference_method,
            mpe=mpe, minimum=minimum, maximum=maximum, span=span, uncertainty=uncertainty,
            chart=svg_image(DeviationPlot(readings, result, metrology, error_display_v2=error_v2).drawing, include_font=True)
            if readings else None,
            repeatability=repeatability_report_data(doc, result),
            number=physical_axis(result.axis_number) or result.axis_number, slot=result.axis_number,
        ))
    plot = RepeatabilityPlot(doc, results)
    if plot.traces:
        data["repeatability_chart"] = {
            "image": svg_image(plot.drawing, include_font=True),
            "caption": plot.caption, "axis_number": plot.traces[0]["axis"], "slot": plot.traces[0]["slot"],
        }
    return data
