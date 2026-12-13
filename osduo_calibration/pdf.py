import re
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
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable, Paragraph, Spacer, Table, TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from osduo_calibration.calculations import (
    INCHES, METRIC, SQUARENESS_METHOD, UNITS, calculation_method, error_precision, mpe_values, report_precision,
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


def table(headers, rows, widths, size=8):
    content = [[p(cell, size, True) for cell in headers]] if headers else []
    content.extend([[cell if isinstance(cell, Flowable) else p(cell, size) for cell in row] for row in rows])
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


class InlineSpec(Flowable):
    """Keep one specification and its unit on the same baseline inside its cell."""

    def __init__(self, value, size=8.5):
        super().__init__()
        self.text = " ".join(value.split())
        self.size = size

    def wrap(self, avail_width, _avail_height):
        natural_width = pdfmetrics.stringWidth(self.text, REGULAR, self.size)
        self.width = min(natural_width, avail_width)
        self.font_size = self.size * self.width / natural_width if natural_width else self.size
        self.height = self.size * 1.24
        return self.width, self.height

    def draw(self):
        self.canv.setFillColor(INK)
        self.canv.setFont(REGULAR, self.font_size)
        self.canv.drawString(0, self.height - self.size, self.text)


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
        self.is_squareness = calculation_method(result) == SQUARENESS_METHOD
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
        c.drawString(left, top + 4, f"Deviation ({error_unit})")
        horizontal_label = "Measurement height" if self.is_squareness else "Nominal position"
        c.drawCentredString((left + right) / 2, 4, f"{horizontal_label} ({length_unit})")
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


def axis_masters(doc, result):
    primary = [result] if result.calibration_master or result.master_name_snapshot else []
    return primary + [row for row in (doc.get("additional_masters") or []) if row.axis_number == result.axis_number]


def master_key(index):
    return f"M{index}"


def reference_table(doc, current_format, build_table=table):
    results = sorted(doc.results, key=lambda row: row.axis_number)
    snapshots = [
        (f"{axis_label(result)} · {master_key(index)}" if len(assignments) > 1 or assignment is not result
         else axis_label(result), assignment)
        for result in results
        for assignments in (axis_masters(doc, result),)
        for index, assignment in enumerate(assignments, 1) if assignment.master_name_snapshot
    ]
    if snapshots and not doc.get("additional_masters"):
        snapshots = [(axis_label(row), row) for row in results]
    if snapshots:
        return build_table(
            ["Measurement Axis", "Calibration Master", "Certificate No.", "Master Validity"],
            [(label,
              (row.master_name_snapshot or "") + (f"\nSerial No.: {row.master_serial_no_snapshot}" if row.master_serial_no_snapshot else ""),
              row.master_certificate_no_snapshot,
              f"Calibrated: {pdf_date(row.master_calibration_date_snapshot)}\nNext Due: {pdf_date(row.master_next_due_date_snapshot)}")
             for label, row in snapshots],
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
    from osduo_calibration.pdf_reference import render_certificate

    return render_certificate(doc, verification_url)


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
        if value in (None, ""):
            return ""
        return fixed(value, precision) if metrology else value

    def deviation(row):
        return fixed(row.deviation_um, 2)

    if result.axis_number:
        readings = doc.readings if result.axis_number == 1 else doc.axis_2_readings
    else:
        readings = (row for row in doc.readings if row.measurement_group == result.measurement_group)
    readings = sorted(readings, key=lambda row: float(row.nominal_mm))
    assignments = axis_masters(doc, result)
    show_source = any(row is not result for row in assignments)
    keys = {row.calibration_master: master_key(index) for index, row in enumerate(assignments, 1)}

    def reading_source(row):
        return (keys.get(row.source_calibration_master or result.calibration_master, ""),) if show_source else ()

    source_header = ["Master"] if show_source else []
    source_width = [WIDTH * .09] if show_source else []
    available_width = WIDTH - sum(source_width)
    elements = []
    specifications = [
        (label, value) for label, value in (
            ("Axis Measuring Range", axis_length_spec(result.measuring_range, length_unit)),
            ("Calibration Range", axis_length_spec(result.calibration_range, length_unit)),
            ("Axis Least Count", axis_length_spec(result.least_count, length_unit)),
            ("Axis Thermal Expansion Coefficient",
             InlineSpec(result.thermal_expansion) if (result.thermal_expansion or "").strip() else None),
        ) if value
    ]
    if specifications:
        elements.extend([build_details(specifications), Spacer(1, 6)])
    elements.append(DeviationPlot(readings, result, metrology, error_display_v2=error_display_v2))
    if result.mpe_base_um not in (None, ""):
        elements.extend([p("Dashed lines show maximum permissible error limits.", 8), Spacer(1, 5)])
    if calculation_method(result) == SQUARENESS_METHOD:
        elements.append(build_table(
            [f"Nominal ({length_unit})", f"Height ({length_unit})", f"Master Self Error ({reading_error_unit})",
             f"Measured Squareness ({error_unit})", f"Squareness Error ({error_unit})", *source_header],
            [(fixed(0, report_precision(unit_system)), shown(r.nominal_mm), self_error(r), shown(r.series_1, error_places),
              deviation(r), *reading_source(r)) for r in readings],
            [available_width * part for part in (.16, .17, .22, .25, .20)] + source_width,
        ))
    else:
        average_precision = (length_display_precision if length_readings or error_display_v2
                             else (8 if unit_system == INCHES else 5))
        combination_width = available_width * .14 if metrology else available_width / 8
        elements.append(build_table(
            [f"{'Nominal Size' if metrology else 'Nominal'} ({length_unit})",
             f"Self Error ({reading_error_unit})", f"Series 1 ({length_unit})",
             f"Series 2 ({length_unit})", f"Series 3 ({length_unit})", f"Average ({length_unit})",
             f"Deviation ({error_unit})", "Combination" if metrology else "Slip Combination", *source_header],
            [(shown(r.nominal_mm), self_error(r), shown(r.series_1), shown(r.series_2), shown(r.series_3),
              fixed(r.average_mm, average_precision) if metrology else f"{r.average_mm:.{average_precision}f}",
              deviation(r), r.combination, *reading_source(r)) for r in readings],
            [(available_width - combination_width) / 7] * 7 + [combination_width] + source_width,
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
