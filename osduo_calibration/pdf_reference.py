"""The standard calibration certificate layout."""

from base64 import b64decode
from functools import partial
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, KeepTogether, PageBreak, SimpleDocTemplate, Spacer, Table, TableStyle

from osduo_calibration.calculations import GROUPS, physical_axis
from osduo_calibration.pdf import (
    BOLD, INK, REGULAR, REPORT_CAPTION_PT, REPORT_SECTION_PT, REPORT_TEXT_PT, REPORT_TITLE_PT, WIDTH,
    InlineSpec, axis_label, axis_measurement_elements, compact_issuer_address, fitted_text, p, pdf_date,
    procedure_caption, qr_widget, reference_table, RepeatabilityPlot, repeatability_report_data, result_text,
)


GREEN = colors.HexColor("#326E59")
RULE = colors.HexColor("#8CAD9E")
TINT = colors.HexColor("#E6F0EB")
SIGNATURE_SPACE = 28


def grid(headers, rows, widths, size=REPORT_TEXT_PT, label_columns=(), *, center_values=False):
    def cell(value, column, header=False):
        if isinstance(value, (Flowable, list)):
            return value
        paragraph = p(value, size, header or column in label_columns, GREEN if header else INK)
        if center_values and column not in label_columns:
            paragraph.style.alignment = TA_CENTER
        return paragraph

    cells = [[cell(value, column, header=True) for column, value in enumerate(headers)]] if headers else []
    cells.extend([
        [cell(value, column) for column, value in enumerate(row)] for row in rows
    ])
    table = Table(cells, colWidths=widths, repeatRows=int(bool(headers)), hAlign="LEFT")
    style = [
        ("FONTNAME", (0, 0), (-1, -1), REGULAR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), .4, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if headers:
        style.append(("BACKGROUND", (0, 0), (-1, 0), TINT))
    if center_values:
        style.extend(("ALIGN", (column, 0), (column, -1), "CENTER")
                     for column in range(len(widths)) if column not in label_columns)
    for column in label_columns:
        style.append(("BACKGROUND", (column, 0), (column, -1), TINT))
    table.setStyle(TableStyle(style))
    return table


def facts(rows, width=WIDTH, *, center_values=False):
    return grid(None, rows, [width * .38, width * .62], label_columns=(0,), center_values=center_values)


def signature_table(calibrated_by, authorized_by):
    return grid(
        ["Calibrated by", "Authorized by"],
        [([Spacer(1, SIGNATURE_SPACE), p(calibrated_by)],
          [Spacer(1, SIGNATURE_SPACE), p(authorized_by)])],
        [WIDTH / 2] * 2,
    )


def customer_block(name, address):
    lines = [line.strip() for line in (address or "").splitlines() if line.strip()]
    # Older snapshots may have one line per locality field. Keep every
    # component, without consulting the live Address when printing them.
    if len(lines) > 3:
        lines = [*lines[:2], ", ".join(part.rstrip(", ") for part in lines[2:])]
    return [p(name), *(InlineSpec(line) for line in lines)]


def band(title):
    panel = grid([title.upper()], [], [WIDTH], size=REPORT_SECTION_PT)
    panel.keepWithNext = True
    return panel


def side_by_side(left, right, left_fraction=.5):
    panel = Table([[left, right]], colWidths=[WIDTH * left_fraction, WIDTH * (1 - left_fraction)], hAlign="LEFT")
    panel.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), REGULAR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), .4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return panel


def snapshot_image(encoded):
    return ImageReader(BytesIO(b64decode(encoded))) if encoded else None


def draw_branding(c, image, text, align, x, top, width, height, size):
    if not (image or text):
        return
    text_capacity = height * .42 if image and text else height
    if image:
        iw, ih = image.getSize()
        image_height = height - text_capacity - 2 if text else height
        scale = min(width / iw, image_height / ih)
        w, h = iw * scale, ih * scale
        shift = {"Center": (width - w) / 2, "Right": width - w}.get(align, 0)
        c.drawImage(image, x + shift, top - h, width=w, height=h, mask="auto")
        top -= h + 2
    if text:
        caption, used = fitted_text(text, width, size, text_capacity, color=GREEN)
        caption.drawOn(c, x, top - used)


def render_certificate(doc, verification_url):
    out = BytesIO()
    current = bool(doc.report_precision_v2)
    metrology = bool(doc.metrology_precision)
    image = snapshot_image(doc.get("letter_head_image_snapshot"))
    footer_image = snapshot_image(doc.get("letter_footer_image_snapshot"))
    footer_text = doc.get("letter_footer_text")
    branded_footer = bool(footer_image or footer_text)
    has_accreditation = bool(doc.get("cc_number") or doc.ulr_number)
    show_accreditation_slot = has_accreditation and doc.get("branding_v2")
    logo = snapshot_image(doc.get("nabl_logo_snapshot")) if show_accreditation_slot and doc.get("cc_number") else None
    wide_header = bool(image and image.getSize()[0] / image.getSize()[1] > 3.5)
    title_depth = 80 if wide_header else 47
    number_depth = max(title_depth + 21, 92 if show_accreditation_slot else 0)
    signoff_top = (119 if branded_footer else 98) + SIGNATURE_SPACE
    report = SimpleDocTemplate(
        out, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=number_depth + 19, bottomMargin=signoff_top + 10,
        title=f"Calibration Certificate {doc.certificate_number}", author=doc.issuer_name or "", initialFontName=REGULAR,
    )

    def cover_header(c, _):
        page_width, page_height = A4
        left = (page_width - WIDTH) / 2
        title_y = page_height - title_depth
        draw_branding(c, image, doc.letter_head_text or (doc.issuer_name if not image else None),
                      doc.letter_head_image_align, left, page_height - 13,
                      WIDTH - (90 if show_accreditation_slot else 0) if wide_header else 122, 43, 9)
        if show_accreditation_slot:
            box_width, box_height = 68, 52
            x, y = left + WIDTH - box_width, page_height - 13 - box_height
            center = x + box_width / 2
            if logo:
                draw_branding(c, logo, None, "Center", x, y + box_height, box_width, box_height, 7)
            else:
                c.setStrokeColor(RULE)
                c.rect(x, y, box_width, box_height, stroke=1, fill=0)
                c.setFillColor(GREEN)
                c.setFont(REGULAR, 7)
                c.drawCentredString(center, y + box_height / 2 - 3, "NABL logo space")
            if doc.get("cc_number"):
                c.setFillColor(colors.black)
                c.setFont(REGULAR, 8)
                c.drawCentredString(center, y - 11, doc.cc_number)
        c.setFillColor(INK)
        c.setFont(BOLD, REPORT_TITLE_PT)
        c.drawCentredString(page_width / 2, title_y, "CALIBRATION CERTIFICATE")
        c.setFont(REGULAR, REPORT_SECTION_PT)
        if doc.ulr_number:
            c.drawString(left, page_height - number_depth, f"ULR {doc.ulr_number}")
        c.drawRightString(left + WIDTH, page_height - number_depth, f"Certificate No. {doc.certificate_number}")
        c.setStrokeColor(RULE)
        c.setLineWidth(.65)
        c.line(left, page_height - number_depth - 6, left + WIDTH, page_height - number_depth - 6)

    class NumberedCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            pages = self._saved_pages
            for state in pages:
                self.__dict__.update(state)
                draw_footer(self, self.getPageNumber(), len(pages))
                super().showPage()
            super().save()

    def draw_footer(c, page, total):
        left = (A4[0] - WIDTH) / 2
        signoffs = signature_table(doc.calibrated_by, doc.authorized_by)
        _, height = signoffs.wrap(WIDTH, signoff_top)
        signoffs.drawOn(c, left, signoff_top - height)
        available_top = signoff_top - height - 5
        if branded_footer:
            footer_top = min(75, available_top)
            draw_branding(c, footer_image, footer_text, doc.get("letter_footer_image_align"),
                          left, footer_top, WIDTH, max(10, footer_top - 26), 8)
        else:
            address = compact_issuer_address(doc.issuer_address)
            caption, used = fitted_text(address, WIDTH, 7, 21)
            caption.style.alignment = TA_CENTER
            caption.drawOn(c, left, min(48, available_top) - used)
        c.setStrokeColor(RULE)
        c.line(left, 22, left + WIDTH, 22)
        c.setFillColor(INK)
        c.setFont(REGULAR, 7)
        c.drawCentredString(A4[0] / 2, 11, f"Page {page} of {total}")

    facts_width = WIDTH * .73
    qr_copy = p("Scan to verify certificate status", 7.5)
    qr_copy.style.alignment = TA_CENTER
    qr_panel = Table([[qr_widget(verification_url, 72, font=REGULAR)], [qr_copy]], colWidths=[WIDTH - facts_width],
                     style=TableStyle([("FONTNAME", (0, 0), (-1, -1), REGULAR),
                                       ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    instrument = [
        ("Device Under Calibration", doc.instrument_type), ("Make (Brand)", doc.instrument_make),
        ("Model", doc.instrument_model), ("OEM Serial Number", doc.oem_serial),
        ("Customer Asset Tag / ID", doc.asset_tag), ("Measuring Axes", doc.measuring_axes),
    ]
    if not doc.model_axes_v2:
        instrument.extend((label, value) for label, value in (
            ("Measuring Range", doc.measuring_range), ("Calibration Range", doc.calibration_range),
            ("Least Count", doc.least_count), ("Thermal Expansion Coefficient",
             InlineSpec(doc.thermal_expansion) if (doc.thermal_expansion or "").strip() else None),
        ) if value)
    method = []
    if doc.procedure_reference or doc.reference_method:
        if not any(row.procedure_name_snapshot or row.standard_name_snapshot for row in doc.results):
            method = (
                [("Procedure Reference", doc.procedure_reference), ("Reference Standard", doc.reference_method)]
                if current else [("Procedure / Reference Method", f"{doc.procedure_reference} / {doc.reference_method}")]
            )
    accreditation = [item for item in (("CC Number", doc.get("cc_number")),
                     ("Calibration ULR Valid Till", pdf_date(doc.get("ulr_valid_till")))) if item[1]]
    story = [
        band("Certificate identification"),
        grid(None, [
            ("Discipline", doc.discipline, "Category", doc.category),
            ("Certificate No.", doc.certificate_number, "Calibration Date", pdf_date(doc.calibration_date)),
            ("Issue Date", pdf_date(doc.issue_date), "Next Due On", pdf_date(doc.due_date)),
        ], [WIDTH * f for f in (.19, .31, .19, .31)], label_columns=(0, 2)),
        *([facts(accreditation)] if accreditation else []),
        Spacer(1, 8), band("Issuer and customer"),
        facts([
            ("Issuing Company", doc.issuer_name), ("Customer", customer_block(doc.customer_name, doc.customer_address)),
            *([("Company Address", doc.issuer_address)] if doc.get("company_address") and branded_footer else []),
            ("Customer PO Number" if doc.calibrated_by_user else "Customer DC / PO Number", doc.customer_reference),
        ]),
        Spacer(1, 8), band("Features of the calibrated instrument"),
        side_by_side(facts(instrument, facts_width), qr_panel, .73),
        Spacer(1, 8), grid(["CALIBRATION DETAILS", "ENVIRONMENTAL CONDITIONS"], [], [WIDTH / 2] * 2),
        side_by_side(
            facts([("Location", doc.calibration_location), ("Condition on Receipt", doc.receipt_condition), *method], WIDTH / 2),
            facts([("Temperature (°C)", doc.temperature), ("Relative Humidity (%)", doc.relative_humidity)], WIDTH / 2),
        ),
        PageBreak(), band("Calibration masters and traceability" if current else "Reference standards and traceability"),
        reference_table(doc, current, build_table=grid),
    ]
    results = sorted(doc.results, key=lambda row: (
        physical_axis(row.axis_number), row.axis_number or GROUPS.index(row.measurement_group),
    ))
    for result in results:
        mpe, minimum, maximum, span, uncertainty = result_text(
            result, current, metrology, error_display_v2=doc.get("error_display_precision_v2"),
        )
        story.append(KeepTogether([
            Spacer(1, 9), band(f"{axis_label(result)} — calibration results"),
            grid(None, [
                *([("Procedure Reference", procedure_caption(result), "Reference Standard",
                    result.standard_name_snapshot)] if result.procedure_name_snapshot or result.standard_name_snapshot else []),
                ("Maximum Permissible Error", mpe, "Maximum Error Measured", span),
                ("Minimum Deviation", minimum, "Maximum Deviation", maximum),
                ("Expanded Uncertainty", uncertainty, "Detailed Readings", "See axis measurement pages"),
            ], [WIDTH * f for f in (.26, .24, .26, .24)], label_columns=(0, 2)),
        ]))
    if doc.report_notes:
        story.extend([Spacer(1, 8), band("Calibration notes"), grid(None, [(doc.report_notes,)], [WIDTH])])
    repeatability_plot = RepeatabilityPlot(doc, results)
    chart_slot = repeatability_plot.traces[0]["slot"] if repeatability_plot.traces else None
    for result in results:
        story.extend([PageBreak(), band(f"Freedom from bias · {axis_label(result)}"), Spacer(1, 6)])
        story.extend(axis_measurement_elements(
            doc, result, current, metrology, build_table=partial(grid, center_values=True),
            build_details=partial(facts, center_values=True),
        ))
        study = repeatability_report_data(doc, result)
        if study:
            story.append(PageBreak())
            introduction = [
                band(f"Repeatability Study · {axis_label(result)}"), Spacer(1, 8),
                band("Repeatability measurement summary"),
                grid(study["summary_headers"], study["summary_rows"], [WIDTH / 4] * 4, center_values=True),
                Spacer(1, 8),
            ]
            if result.axis_number == chart_slot:
                introduction.extend([
                    band("Repeatability Chart - All Studied Axes"), Spacer(1, 4),
                    p(repeatability_plot.caption, REPORT_CAPTION_PT), Spacer(1, 4), repeatability_plot, Spacer(1, 6),
                ])
            for index, table in enumerate(study["measurement_tables"]):
                reading_width = WIDTH * .63 / (len(table["headers"]) - 3)
                reading_block = [
                    band(f"Axis {physical_axis(result.axis_number)} - Repeatability Readings"),
                    p(study["measurement_caption"], REPORT_CAPTION_PT), Spacer(1, 4),
                    grid(table["headers"], table["rows"],
                         [WIDTH * .08, WIDTH * .17, *([reading_width] * (len(table["headers"]) - 3)), WIDTH * .12],
                         center_values=True),
                    Spacer(1, 8),
                ]
                # Keep the chart and the first readings block on the same page;
                # only later blocks in a wide study may continue separately.
                story.append(KeepTogether(introduction + reading_block if index == 0 else reading_block))
    report.build(story, onFirstPage=cover_header, onLaterPages=cover_header, canvasmaker=NumberedCanvas)
    return out.getvalue()
