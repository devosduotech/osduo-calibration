import re
from base64 import b64decode
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from math import ceil, floor
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from osduo_calibration.calculations import (
    GROUPS, INCHES, METRIC, SQUARENESS, UNITS, error_precision, mpe_values, report_precision,
)

FONT_DIR = Path(__file__).with_name("fonts")
REGULAR = "DejaVuSans"
BOLD = "DejaVuSans-Bold"
pdfmetrics.registerFont(TTFont(REGULAR, str(FONT_DIR / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont(BOLD, str(FONT_DIR / "DejaVuSans-Bold.ttf")))


INK = colors.HexColor("#19272D")
ACCENT = colors.HexColor("#215967")
BORDER = colors.HexColor("#BBC9CB")
PAPER = colors.HexColor("#EAF1F2")
WIDTH = A4[0] - 84
STICKER_SIZE = (87 * mm, 46 * mm)
SPEC_NUMBER = r"[+\-−±]?[ \t]*(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+\-−]?\d+)?"
UNITLESS_LENGTH_SPEC = re.compile(rf"{SPEC_NUMBER}(?:[ \t]*(?:[-–—±]|to)[ \t]*{SPEC_NUMBER})?", re.I)


def pdf_date(value):
    return date.fromisoformat(str(value)).strftime("%d %B %Y") if value else ""


def p(value, size=9, bold=False, color=INK):
    style = ParagraphStyle(
        "calibration", fontName=BOLD if bold else REGULAR,
        fontSize=size, leading=size * 1.24, textColor=color, splitLongWords=True,
    )
    text = escape(str(value) if value is not None else "").replace("\n", "<br/>")
    return Paragraph(text, style)


def heading(title):
    return [Spacer(1, 12), p(title, 11, True, ACCENT), Spacer(1, 5)]


def table(headers, rows, widths, size=8):
    content = [[p(cell, size, True) for cell in headers]] if headers else []
    content.extend([[p(cell, size) for cell in row] for row in rows])
    grid = Table(content, colWidths=widths, repeatRows=int(bool(headers)), hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if headers:
        style.append(("BACKGROUND", (0, 0), (-1, 0), PAPER))
    grid.setStyle(TableStyle(style))
    return grid


def details(rows, width=WIDTH):
    return table(None, rows, [width * 0.36, width * 0.64], size=9)


def axis_length_spec(value, length_unit):
    if value and UNITLESS_LENGTH_SPEC.fullmatch(value.strip()):
        return f"{value.strip()} {length_unit}"
    return value


def qr_widget(url, size):
    widget = QrCodeWidget(url, barWidth=size, barHeight=size)
    drawing = Drawing(size, size)
    drawing.add(widget)
    return drawing


class DeviationPlot(Flowable):
    def __init__(self, readings, result, metrology=False, *, error_display_v2=False):
        super().__init__()
        self.width = WIDTH
        self.height = 155
        self.points = sorted((float(row.nominal_mm), row.deviation_um) for row in readings)
        self.unit_system = result.unit_system or METRIC
        self.metrology = metrology
        self.error_places = 2 if error_display_v2 else error_precision(self.unit_system)
        base, divisor = mpe_values(result)
        self.bounds = None if base is None else [
            (position, float(base) + (position / float(divisor) if divisor else 0))
            for position, _ in self.points
        ]

    def draw(self):
        c = self.canv
        left, bottom, right, top = 49, 30, self.width - 15, self.height - 14
        length_unit, error_unit, _ = UNITS[self.unit_system]
        xmax = (self.points[-1][0] or 1) if self.unit_system == INCHES else max(1, self.points[-1][0])
        values = [y for _, y in self.points] + [0]
        if self.bounds:
            limit = self.bounds[-1][1]
            values.extend((-limit, limit))
        low, high = min(values), max(values)
        step = max(0.1, (high - low) / 5)
        low, high = floor(low / step) * step, ceil(high / step) * step
        if high == low:
            low, high = -1, 1

        def x(position):
            return left + position / xmax * (right - left)

        def y(value):
            return bottom + (value - low) / (high - low) * (top - bottom)

        c.setFont(REGULAR, 7)
        c.setFillColor(INK)
        for i in range(6):
            value = low + (high - low) * i / 5
            c.setStrokeColor(BORDER)
            c.line(left, y(value), right, y(value))
            c.drawRightString(left - 4, y(value) - 2,
                              fixed(value, self.error_places) if self.metrology else f"{value:.3g}")
            position = xmax * i / 5
            c.drawCentredString(x(position), bottom - 10,
                                fixed(position, report_precision(self.unit_system)) if self.metrology else f"{position:.5g}")
        c.drawString(0, top + 4, error_unit)
        c.drawCentredString((left + right) / 2, 4, f"Nominal position ({length_unit})")
        c.setStrokeColor(BORDER)
        c.line(left, bottom, left, top)

        if self.bounds:
            c.setStrokeColor(colors.HexColor("#A95B32"))
            c.setDash(3, 2)
            for sign in (-1, 1):
                for (a, b), (d, e) in zip(self.bounds, self.bounds[1:]):
                    c.line(x(a), y(b * sign), x(d), y(e * sign))
                if len(self.bounds) == 1:
                    c.circle(x(self.bounds[0][0]), y(self.bounds[0][1] * sign), 2)
            c.setDash()
        c.setStrokeColor(ACCENT)
        c.setFillColor(ACCENT)
        for (a, b), (d, e) in zip(self.points, self.points[1:]):
            c.line(x(a), y(b), x(d), y(e))
        for position, value in self.points:
            c.circle(x(position), y(value), 1.9, stroke=0, fill=1)


def axis_label(result):
    return f"Axis {result.axis_number} · {result.measurement_group}" if result.axis_number else result.measurement_group


def fixed(value, precision):
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    return format(rounded or abs(rounded), f".{precision}f")


def result_text(result, show_row_unit=False, current_format=False, metrology=False, *, error_display_v2=False):
    units = result.unit_system or METRIC
    _, error_unit, _ = UNITS[units]
    precision = (2 if error_display_v2 else error_precision(units) if metrology
                 else report_precision(units) if current_format else 2)

    def display_error(value):
        number = fixed(value, precision) if error_display_v2 else f"{value:.{precision}f}"
        return number + unit_suffix

    base, divisor = mpe_values(result)
    limit = f"{base:g} {error_unit}" if base is not None else "—"
    if divisor:
        limit = f"{base:g} + L / {divisor:g} {error_unit}"
    unit_suffix = f" {error_unit}" if show_row_unit else ""
    return [
        axis_label(result), limit, display_error(result.minimum_um), display_error(result.maximum_um),
        display_error(result.span_um),
        f"±{result.uncertainty_um} {error_unit}, k={result.coverage_factor}, {result.confidence_percent}%",
    ]


def reference_table(doc, current_format, build_table=table):
    results = sorted(doc.results, key=lambda row: row.axis_number)
    if any(row.master_name_snapshot for row in results):
        return build_table(
            ["Measurement Axis", "Calibration Master", "Certificate No.", "Master Validity"],
            [(axis_label(row),
              (row.master_name_snapshot or "") + (f"\nSerial No.: {row.master_serial_no_snapshot}" if row.master_serial_no_snapshot else ""),
              row.master_certificate_no_snapshot,
              f"Calibrated: {pdf_date(row.master_calibration_date_snapshot)}\nNext Due: {pdf_date(row.master_next_due_date_snapshot)}")
             for row in results],
            [WIDTH * x for x in (.19, .28, .26, .27)],
        )
    standards = [(axis_label(row), row.reference_standard_name) for row in results if row.reference_standard_name]
    if standards:
        return build_table(["Measurement Axis", "Calibration Master" if current_format else "Reference Standard"],
                           standards, [WIDTH * .44, WIDTH * .56])
    return build_table(
        ["Reference Standard", "Serial No.", "Certificate No.", "Calibrated By", "Valid Until"],
        [(r.standard_name, r.standard_serial, r.reference_certificate, r.provider, pdf_date(r.valid_until))
         for r in doc.traceability], [WIDTH * x for x in (.25, .13, .20, .23, .19)],
    )


def certificate_pdf(doc, verification_url):
    issuer = doc.issuer_name or ""
    current_format = bool(doc.report_precision_v2)
    metrology = bool(doc.metrology_precision)
    letter_image = (
        ImageReader(BytesIO(b64decode(doc.letter_head_image_snapshot))) if doc.letter_head_image_snapshot else None
    )
    header_offset = 48 if letter_image or doc.letter_head_text else 0
    out = BytesIO()
    report = SimpleDocTemplate(
        out, pagesize=A4, leftMargin=36, rightMargin=36,
        topMargin=95 + header_offset, bottomMargin=87, title=f"Calibration Certificate {doc.certificate_number}",
        author=issuer,
    )

    def frame(c, _):
        width, height = A4
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 9)
        if letter_image:
            image_width, image_height = letter_image.getSize()
            scale = min(WIDTH / image_width, 48 / image_height)
            w, h = image_width * scale, image_height * scale
            shift = {"Center": (WIDTH - w) / 2, "Right": WIDTH - w}.get(doc.letter_head_image_align, 0)
            c.drawImage(letter_image, 42 + shift, height - 20 - h, width=w, height=h, mask="auto")
        else:
            text, used = fitted_text(doc.letter_head_text or issuer, WIDTH, 9,
                                     60 if header_offset else 24, bold=True, color=ACCENT)
            text.drawOn(c, 42, height - 29 - used)
        c.setFillColor(INK)
        c.setFont(BOLD, 17)
        c.drawString(42, height - 60 - header_offset, "CALIBRATION CERTIFICATE")
        c.setFont(REGULAR, 9)
        c.drawString(42, height - 77 - header_offset, doc.certificate_number)
        if doc.ulr_number:
            c.drawRightString(width - 42, height - 77 - header_offset, f"ULR {doc.ulr_number}")
        c.setStrokeColor(BORDER)
        c.line(42, height - 85 - header_offset, width - 42, height - 85 - header_offset)
        c.line(42, 71, width - 42, 71)
        for x, caption in (
            (42, f"Calibrated by  {doc.calibrated_by}"),
            (width / 2, f"Authorized by  {doc.authorized_by}"),
        ):
            line = p(caption, 8)
            _, line_height = line.wrap(width / 2 - 44, 34)
            line.drawOn(c, x, max(35, 65 - line_height))
        c.setFont(REGULAR, 7.5)
        c.drawRightString(width - 42, 19, f"Page {c.getPageNumber()}")

    story = [
        details([
            ("Issuing Company", f"{issuer}\n{doc.issuer_address or ''}"),
            ("Discipline / Category", f"{doc.discipline} / {doc.category}"),
            ("Calibration Date", pdf_date(doc.calibration_date)),
            ("Issue Date", pdf_date(doc.issue_date)),
            ("Next Due On", pdf_date(doc.due_date)),
            ("Customer", f"{doc.customer_name}\n{doc.customer_address}"),
            ("Customer PO Number" if doc.calibrated_by_user else "Customer DC / PO Number",
             doc.customer_reference),
        ]),
        *heading("Instrument and features"),
        details([
            ("Device Under Calibration", doc.instrument_type),
            ("Make / Model", f"{doc.instrument_make} / {doc.instrument_model}"),
            ("OEM Serial Number", doc.oem_serial),
            ("Asset Tag / ID", doc.asset_tag),
            *([] if doc.model_axes_v2 else [
                ("Measuring Range", doc.measuring_range),
                *([("Calibration Range", doc.calibration_range)] if doc.calibration_range else []),
                ("Least Count", doc.least_count),
            ]),
            ("Measuring Axes", doc.measuring_axes),
            *([] if doc.model_axes_v2 else [("Thermal Expansion Coefficient", doc.thermal_expansion)]),
        ]),
        *heading("Calibration details and environmental conditions"),
        details([
            ("Location / Receipt Condition", f"{doc.calibration_location} / {doc.receipt_condition}"),
            *(
                [("Procedure Reference", doc.procedure_reference), ("Reference Standard", doc.reference_method)]
                if current_format else
                [("Procedure / Reference Method", f"{doc.procedure_reference} / {doc.reference_method}")]
            ),
            ("Temperature / Relative Humidity", f"{doc.temperature} °C / {doc.relative_humidity} %"),
        ]),
        Spacer(1, 10),
        Table([[qr_widget(verification_url, 60), p("Scan to verify certificate status.", 8)]],
              colWidths=[70, WIDTH - 70], hAlign="LEFT",
              style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]),
        PageBreak(),
        *heading("Calibration masters and traceability" if current_format else "Reference standards and traceability"),
        reference_table(doc, current_format),
        *heading("Calibration results and expanded uncertainty"),
    ]
    results = sorted(doc.results, key=lambda row: row.axis_number or GROUPS.index(row.measurement_group))
    error_units = {UNITS[row.unit_system or METRIC][1] for row in results}
    mixed_units = len(error_units) > 1
    summary_unit = "" if mixed_units else f" ({next(iter(error_units), UNITS[METRIC][1])})"
    story.append(table(
        ["Measurement", "MPE", f"Min.{summary_unit}", f"Max.{summary_unit}",
         f"Max. Error{summary_unit}", "Uncertainty"],
        [result_text(row, mixed_units, current_format, metrology, error_display_v2=doc.get("error_display_precision_v2"))
         for row in results],
        [WIDTH * x for x in (.19, .17, .11, .11, .15, .27)],
    ))
    if doc.report_notes:
        story.extend([*heading("Report notes"), p(doc.report_notes)])
    for result in results:
        story.extend([PageBreak(), *heading(f"Freedom from bias · {axis_label(result)}")])
        story.extend(axis_measurement_elements(doc, result, current_format, metrology))

    report.build(story, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()


def axis_measurement_elements(doc, result, current_format, metrology, build_table=table, build_details=details):
    unit_system = result.unit_system or METRIC
    length_unit, error_unit, _ = UNITS[unit_system]
    length_readings = bool(result.master_name_snapshot or result.reference_standard_name)
    reading_error_unit = length_unit if length_readings else error_unit
    error_display_v2 = bool(doc.get("error_display_precision_v2"))
    error_places = 2 if error_display_v2 else error_precision(unit_system)
    length_display_precision = (
        report_precision(unit_system) if current_format else
        (6 if unit_system == INCHES else (4 if doc.signed_deviation else 3))
    )

    def self_error(row):
        value = row.self_error_length if length_readings else row.self_error_um
        return shown(value, length_display_precision if length_readings else error_places)

    def shown(value, precision=length_display_precision):
        return fixed(value, precision) if metrology else value

    def deviation(row):
        if length_readings:
            return (fixed(row.deviation_length, length_display_precision) if metrology
                    else f"{row.deviation_length:.{length_display_precision}f}")
        return f"{row.deviation_um:.2f}"

    if result.axis_number:
        readings = doc.readings if result.axis_number == 1 else doc.axis_2_readings
    else:
        readings = (row for row in doc.readings if row.measurement_group == result.measurement_group)
    readings = sorted(readings, key=lambda row: float(row.nominal_mm))
    elements = []
    specifications = [
        (label, value) for label, value in (
            ("Axis Measuring Range", axis_length_spec(result.measuring_range, length_unit)),
            ("Calibration Range", axis_length_spec(result.calibration_range, length_unit)),
            ("Axis Least Count", axis_length_spec(result.least_count, length_unit)),
            ("Axis Thermal Expansion Coefficient", result.thermal_expansion),
        ) if value
    ]
    if specifications:
        elements.extend([build_details(specifications), Spacer(1, 6)])
    elements.append(DeviationPlot(readings, result, metrology, error_display_v2=error_display_v2))
    if result.mpe_base_um not in (None, ""):
        elements.extend([p("Dashed lines show maximum permissible error limits.", 8), Spacer(1, 5)])
    if result.measurement_group == SQUARENESS:
        elements.append(build_table(
            [f"Height ({length_unit})", f"Master Self Error ({reading_error_unit})",
             f"Measured Squareness ({error_unit})", f"Squareness Error ({reading_error_unit})"],
            [(shown(r.nominal_mm), self_error(r), shown(r.series_1, error_places),
              deviation(r)) for r in readings],
            [WIDTH / 4] * 4,
        ))
    else:
        average_precision = (length_display_precision if length_readings or error_display_v2
                             else (8 if unit_system == INCHES else 5))
        combination_width = WIDTH * .14 if metrology else WIDTH / 8
        elements.append(build_table(
            [f"{'Nominal Size' if metrology else 'Nominal'} ({length_unit})",
             f"Self Error ({reading_error_unit})", f"Series 1 ({length_unit})",
             f"Series 2 ({length_unit})", f"Series 3 ({length_unit})", f"Average ({length_unit})",
             f"Deviation ({reading_error_unit})", "Combination" if metrology else "Slip Combination"],
            [(shown(r.nominal_mm), self_error(r), shown(r.series_1), shown(r.series_2), shown(r.series_3),
              fixed(r.average_mm, average_precision) if metrology else f"{r.average_mm:.{average_precision}f}",
              deviation(r), r.combination) for r in readings],
            [(WIDTH - combination_width) / 7] * 7 + [combination_width],
        ))
    return elements


def fitted_text(value, available_width, max_size, max_height, bold=False, color=INK):
    size = max_size
    while size >= 4:
        content = p(value, size, bold, color)
        _, height = content.wrap(available_width, max_height)
        if height <= max_height:
            return content, height
        size -= 0.5
    text = " ".join(str(value or "").split())
    size = 4
    while pdfmetrics.stringWidth(text + "…", BOLD if bold else REGULAR, size) > available_width:
        text = text[:-1]
    content = p(text.rstrip() + "…", size, bold, color)
    return content, content.wrap(available_width, max_height)[1]


def sticker_pdf(doc, verification_url):
    out = BytesIO()
    width, height = STICKER_SIZE
    c = canvas.Canvas(out, pagesize=STICKER_SIZE)
    c.setTitle(f"Calibration Sticker {doc.certificate_number}")
    c.setFillColor(INK)
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.rect(2, 2, width - 4, height - 4)
    issuer, used = fitted_text(doc.issuer_name, width - 12, 11, 16, bold=True)
    issuer.style.alignment = 1
    issuer.drawOn(c, 6, height - 10 - used / 2)
    top = height - 20
    bottom = 24
    qr_width = 77
    label_width = 69
    cut = width - qr_width - 2
    step = (top - bottom) / 7
    c.line(2, top, width - 2, top)
    c.line(2, bottom, width - 2, bottom)
    c.line(cut, bottom, cut, top)
    c.line(label_width, bottom, label_width, top)
    rows = [
        ("Customer", doc.customer_name), ("Certificate No.", doc.certificate_number),
        ("OEM S. No.", doc.oem_serial), ("Asset Tag / ID", doc.asset_tag),
        ("Calibration Date", pdf_date(doc.calibration_date)), ("Next Due On", pdf_date(doc.due_date)),
        ("Calibrated By", doc.calibrated_by),
    ]
    for i, (label, value) in enumerate(rows):
        y = top - (i + 1) * step
        c.line(2, y, cut, y)
        c.setFont(BOLD, 7)
        c.drawString(5, y + (step - 7) / 2 + 1, label)
        content, used = fitted_text(value, cut - label_width - 5, 7, step - 1)
        content.drawOn(c, label_width + 3, y + (step - used) / 2)
    size = min(qr_width, top - bottom) - 8
    qr_widget(verification_url, size).drawOn(c, cut + (qr_width - size) / 2, bottom + (top - bottom - size) / 2)
    lines = (line.strip().rstrip(", \t") for line in (doc.issuer_address or "").splitlines())
    address = " · ".join(line for line in lines if line)
    issuer_address, used = fitted_text(address, width - 12, 6.5, 19)
    issuer_address.style.alignment = 1
    issuer_address.drawOn(c, 6, (bottom - used) / 2)
    c.showPage()
    c.save()
    return out.getvalue()
