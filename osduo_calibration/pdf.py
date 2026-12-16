import json
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from math import ceil, floor, log10
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, Spacer
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from osduo_calibration.calculations import (
    INCHES, LENGTH_METHOD, MAX_AXES, METRIC, SQUARENESS_METHOD, UNITS, assignment_matches, group_readings, physical_axis,
    calculation_method, decimal_text, decimal_value,
    error_precision, mpe_values, report_precision,
)
from osduo_calibration.repeatability import METHOD_LABELS, TWO_SIGMA, repeatability_result

FONT_DIR = Path(__file__).with_name("fonts")
REGULAR, BOLD = PRINT_FONTS = ("Inter-Regular", "Inter-Bold")
for font in PRINT_FONTS:
    pdfmetrics.registerFont(TTFont(font, str(FONT_DIR / f"{font}.ttf")))

REPORT_TEXT_PT = 8.5
REPORT_SECTION_PT = 9
REPORT_TITLE_PT = 16
REPORT_CAPTION_PT = 8
STICKER_TEXT_PT = 7
STICKER_TITLE_PT = 11
STICKER_ADDRESS_PT = 6.5

INK = colors.HexColor("#19272D")
ACCENT = colors.HexColor("#215967")
BORDER = colors.HexColor("#BBC9CB")
WIDTH = A4[0] - 84
STICKER_SIZE = (87 * mm, 46 * mm)
SPEC_NUMBER = r"[+\-−±]?[ \t]*(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+\-−]?\d+)?"
UNITLESS_LENGTH_SPEC = re.compile(rf"{SPEC_NUMBER}(?:[ \t]*(?:[-–—±]|to)[ \t]*{SPEC_NUMBER})?", re.I)
REPEATABILITY_COLORS = tuple(map(colors.HexColor, ("#0059A9", "#AD4600", "#00765E", "#773F99", "#A71B4F", "#675700")))
REPEATABILITY_DASHES = (None, [5, 2], [2, 2], [9, 3], [7, 2, 2, 2], [5, 2, 2, 2],
                        [9, 2, 2, 2, 2, 2], [4, 4], [2, 4])


def pdf_date(value):
    return date.fromisoformat(str(value)).strftime("%d %B %Y") if value else ""


def p(value, size=REPORT_TEXT_PT, bold=False, color=INK):
    style = ParagraphStyle(
        "calibration", fontName=PRINT_FONTS[bool(bold)],
        fontSize=size, leading=size * 1.24, textColor=color, splitLongWords=True,
    )
    text = escape(str(value) if value is not None else "").replace("\n", "<br/>")
    return Paragraph(text, style)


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


def qr_widget(url, size, *, font=None):
    widget = QrCodeWidget(url, barWidth=size, barHeight=size)
    drawing = Drawing(size, size)
    if font:
        drawing.initialFontName = font
    drawing.add(widget)
    return drawing


class DeviationPlot(Flowable):
    def __init__(self, readings, result, metrology=False, *, error_display_v2=False, font=REGULAR):
        super().__init__()
        self.width, self.height = WIDTH, 155
        self.drawing = Drawing(self.width, self.height)
        self.drawing.initialFontName = font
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
        if self.points:
            self.build_chart(font)

    def deviation_ticks(self, values):
        if self.is_squareness:
            # Frontal squareness is an error about zero, not the measurement
            # height. Keep signed ticks balanced and large enough to display.
            target = max(10 ** -self.error_places, max(map(abs, values)) / 3)
            magnitude = 10 ** floor(log10(target))
            step = next(multiple * magnitude for multiple in (1, 2, 2.5, 5, 10)
                        if multiple * magnitude >= target)
            return [index * step for index in range(-3, 4)]
        low, high = min(values), max(values)
        step = max(0.1, (high - low) / 5)
        low, high = floor(low / step) * step, ceil(high / step) * step
        if high == low:
            low, high = -1, 1
        return [low + (high - low) * i / 5 for i in range(6)]

    def draw(self):
        self.drawing.drawOn(self.canv, 0, 0)

    def build_chart(self, font):
        add = self.drawing.add
        left, bottom, right, top = 49, 30, self.width - 15, self.height - 14
        length_unit, error_unit, _ = UNITS[self.unit_system]
        xmax = (self.points[-1][0] or 1) if self.unit_system == INCHES else max(1, self.points[-1][0])
        values = [y for _, y in self.points] + [0]
        if self.bounds:
            limit = self.bounds[-1][1]
            values.extend((-limit, limit))
        ticks = self.deviation_ticks(values)
        low, high = ticks[0], ticks[-1]

        def x(position):
            return left + position / xmax * (right - left)

        def y(value):
            return bottom + (value - low) / (high - low) * (top - bottom)

        def text(x, y, value, anchor="start"):
            add(String(x, y, value, fontName=font, fontSize=REPORT_CAPTION_PT, fillColor=INK, textAnchor=anchor))

        for i, value in enumerate(ticks):
            add(Line(left, y(value), right, y(value),
                     strokeColor=ACCENT if self.is_squareness and value == 0 else BORDER))
            text(left - 4, y(value) - 2, fixed(value, self.error_places) if self.metrology else f"{value:.3g}", "end")
        for i in range(6):
            position = xmax * i / 5
            text(x(position), bottom - 10,
                 fixed(position, report_precision(self.unit_system)) if self.metrology else f"{position:.5g}", "middle")
        text(left, top + 4, f"Deviation ({error_unit})")
        horizontal_label = "Measurement height" if self.is_squareness else "Nominal position"
        text((left + right) / 2, 4, f"{horizontal_label} ({length_unit})", "middle")
        add(Line(left, bottom, left, top, strokeColor=BORDER))

        if self.bounds:
            limit_color = colors.HexColor("#A95B32")
            for sign in (-1, 1):
                for (a, b), (d, e) in zip(self.bounds, self.bounds[1:]):
                    add(Line(x(a), y(b * sign), x(d), y(e * sign), strokeColor=limit_color, strokeDashArray=[3, 2]))
                if len(self.bounds) == 1:
                    add(Circle(x(self.bounds[0][0]), y(self.bounds[0][1] * sign), 2,
                               strokeColor=limit_color, fillColor=None, strokeDashArray=[3, 2]))
        for (a, b), (d, e) in zip(self.points, self.points[1:]):
            add(Line(x(a), y(b), x(d), y(e), strokeColor=ACCENT))
        for position, value in self.points:
            add(Circle(x(position), y(value), 1.9, strokeColor=None, fillColor=ACCENT))


def axis_label(result):
    return f"Axis {physical_axis(result.axis_number)} · {result.measurement_group}" if result.axis_number else result.measurement_group


def procedure_caption(result):
    label, revision = result.procedure_name_snapshot, result.get("procedure_revision_snapshot")
    return f"{label} ({revision})" if label and revision and revision != label else label or revision


def fixed(value, precision):
    rounded = Decimal(str(value)).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    return format(rounded or abs(rounded), f".{precision}f")


def result_text(result, current_format, metrology, *, error_display_v2=False):
    units = result.unit_system or METRIC
    _, error_unit, _ = UNITS[units]
    precision = (2 if error_display_v2 else error_precision(units) if metrology
                 else report_precision(units) if current_format else 2)

    def display_error(value):
        number = fixed(value, precision) if error_display_v2 else f"{value:.{precision}f}"
        return f"{number} {error_unit}"

    base, divisor = mpe_values(result)
    limit = f"{base:g} {error_unit}" if base is not None else "—"
    if divisor:
        limit = f"{base:g} + L / {divisor:g} {error_unit}"
    return [
        limit, display_error(result.minimum_um), display_error(result.maximum_um),
        display_error(result.span_um),
        f"±{result.uncertainty_um} {error_unit}, k={result.coverage_factor}, {result.confidence_percent}%",
    ]


def axis_masters(doc, result):
    primary = [result] if result.calibration_master or result.master_name_snapshot else []
    return primary + [row for row in (doc.get("additional_masters") or []) if assignment_matches(row, result)]


def master_key(index):
    return f"M{index}"


def reference_table(doc, current_format, *, build_table):
    results = sorted(doc.results, key=lambda row: (physical_axis(row.axis_number), row.axis_number))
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


def axis_measurement_data(doc, result, current_format, metrology):
    unit_system = result.unit_system or METRIC
    length_unit, error_unit, factor = UNITS[unit_system]
    squareness = calculation_method(result) == SQUARENESS_METHOD
    legacy_squareness = squareness and not doc.get("squareness_length_input")
    length_display_precision = (
        report_precision(unit_system) if current_format else
        (6 if unit_system == INCHES else (4 if doc.signed_deviation else 3))
    )

    def self_error(row):
        if row.self_error_length not in (None, ""):
            return shown(row.self_error_length)
        return shown(as_length(row.self_error_um))

    def as_length(value):
        return Decimal(str(value)) / factor if value not in (None, "") else None

    def shown(value, precision=length_display_precision):
        if value in (None, ""):
            return ""
        return fixed(value, precision) if metrology else value

    def deviation(row):
        return fixed(row.deviation_um, 2)

    if result.axis_number:
        readings = group_readings(doc, result.axis_number)
    else:
        readings = (row for row in doc.readings if row.measurement_group == result.measurement_group)
    readings = sorted(readings, key=lambda row: float(row.nominal_mm))
    specifications = [
        (label, value) for label, value in (
            ("Axis Measuring Range", axis_length_spec(result.measuring_range, length_unit)),
            ("Calibration Range", axis_length_spec(result.calibration_range, length_unit)),
            ("Axis Least Count", axis_length_spec(result.least_count, length_unit)),
            ("Axis Thermal Expansion Coefficient", (result.thermal_expansion or "").strip()),
        ) if value
    ]
    position_label = "Nominal Height" if squareness else "Nominal Size"
    headers = [f"{position_label} ({length_unit})", f"Self Error ({length_unit})",
               f"Series 1 ({length_unit})", f"Series 2 ({length_unit})", f"Series 3 ({length_unit})",
               f"Average ({length_unit})", f"Deviation ({error_unit})"]
    rows = []
    for reading in readings:
        series_1 = as_length(reading.series_1) if legacy_squareness else reading.series_1
        values = [shown(reading.nominal_mm), self_error(reading), shown(series_1),
                  shown(reading.series_2), shown(reading.series_3),
                  shown(series_1 if squareness else reading.average_mm), deviation(reading)]
        if not squareness:
            values.append(reading.combination)
        rows.append(values)
    combination_width = 0 if squareness else WIDTH * .14
    widths = [(WIDTH - combination_width) / 7] * 7
    if not squareness:
        headers.append("Combination")
        widths.append(combination_width)
    return specifications, readings, headers, rows, widths


def repeatability_samples(doc, result):
    positions = json.loads(doc.get("repeatability_plan") or "{}").get(str(result.axis_number))
    if not positions:
        return []
    observed = {(row.nominal_size, row.sequence): decimal_value(row.measured_value, "Repeatability reading")
                for row in doc.get("repeatability_readings") if row.axis_number == result.axis_number}
    length = calculation_method(result) == LENGTH_METHOD
    corrections = {
        decimal_value(row.nominal_mm, "Nominal size"): decimal_value(row.self_error_length, "Self error", places=14)
        for row in group_readings(doc, result.axis_number) if row.self_error_length not in (None, "")
    } if length else {}
    samples = []
    for point in positions:
        nominal = point["nominal_size"]
        reference = nominal
        if length:
            size = decimal_value(nominal, "Nominal size")
            error = corrections.get(size)
            # Use the correction saved on the certificate, including the sum for a stack.
            reference = decimal_text(size + error) if error is not None else "—"
        samples.append(({**point, "reference_position": reference},
                        [observed[nominal, sequence] for sequence in range(1, point["count"] + 1)]))
    return samples


def repeatability_chart_data(doc, results):
    studies = [(result, repeatability_samples(doc, result)) for result in results]
    studies = [(result, samples) for result, samples in studies if samples]
    systems = {result.unit_system or METRIC for result, _ in studies}
    error_unit = "µin" if systems == {INCHES} else "µm"
    traces = []
    for result, samples in studies:
        unit_system = result.unit_system or METRIC
        length_unit, _, native_factor = UNITS[unit_system]
        # 1 inch = 25.4 mm. Only the graph's vertical scale changes for mixed-unit studies.
        factor = 25_400 if unit_system == INCHES and error_unit == "µm" else native_factor
        for index, (point, values) in enumerate(samples):
            mean = sum(values) / len(values)
            traces.append({
                "axis": physical_axis(result.axis_number), "slot": result.axis_number,
                "group": result.measurement_group,
                "position": f'{point["reference_position"]} {length_unit}',
                "dash": REPEATABILITY_DASHES[(result.axis_number - 1) // MAX_AXES * 3 + index],
                "values": [float((value - mean) * factor) for value in values],
            })
    return error_unit, traces, len(systems) > 1


class RepeatabilityPlot(Flowable):
    def __init__(self, doc, results, *, font=REGULAR):
        super().__init__()
        error_unit, self.traces, mixed_units = repeatability_chart_data(doc, results)
        self.caption = "Each series is centered on the mean of its raw readings."
        if mixed_units:
            self.caption += " Inch readings are converted to µm for the chart only."
        legend_height = 14 * ceil(len(self.traces) / 2)
        self.width, self.height = WIDTH, 175 + legend_height
        self.drawing = Drawing(self.width, self.height)
        self.drawing.initialFontName = font
        if self.traces:
            self.build_chart(error_unit, legend_height, font)

    def draw(self):
        self.drawing.drawOn(self.canv, 0, 0)

    def build_chart(self, error_unit, legend_height, font):
        add = self.drawing.add
        left, right, bottom, top = 60, self.width - 15, legend_height + 35, self.height - 18
        max_reading = max(len(trace["values"]) for trace in self.traces)
        max_value = max(abs(value) for trace in self.traces for value in trace["values"])
        target = max_value / 3 if max_value else .01
        magnitude = 10 ** floor(log10(target))
        tick = next(step * magnitude for step in (1, 2, 2.5, 5, 10) if step * magnitude >= target)
        bound = 3 * tick

        def x(reading):
            return left + (reading - 1) / (max_reading - 1) * (right - left)

        def y(value):
            return bottom + (value + bound) / (2 * bound) * (top - bottom)

        def text(x, y, value, anchor="start"):
            add(String(x, y, value, fontName=font, fontSize=REPORT_CAPTION_PT, fillColor=INK, textAnchor=anchor))

        for i in range(-3, 4):
            value = i * tick
            add(Line(left, y(value), right, y(value), strokeColor=INK if i == 0 else BORDER))
            text(left - 6, y(value) - 3, f"{value:.4g}", "end")
        reading_ticks = sorted({1 + round(i * (max_reading - 1) / 5) for i in range(6)})
        for reading in reading_ticks:
            text(x(reading), bottom - 12, str(reading), "middle")
        text(left, top + 7, f"Reading − position mean ({error_unit})")
        text((left + right) / 2, bottom - 26, "Reading number", "middle")
        add(Line(left, bottom, left, top, strokeColor=BORDER))

        for index, trace in enumerate(self.traces):
            color = REPEATABILITY_COLORS[trace["axis"] - 1]
            coordinates = [(x(i), y(value)) for i, value in enumerate(trace["values"], 1)]
            add(PolyLine(coordinates, strokeColor=color, strokeWidth=1.2, strokeDashArray=trace["dash"]))
            if len(coordinates) <= 20:
                for px, py in coordinates:
                    add(Circle(px, py, 1.9, fillColor=color, strokeColor=None))
            lx, ly = 8 + index % 2 * self.width / 2, legend_height - 8 - index // 2 * 14
            add(Line(lx, ly + 2, lx + 24, ly + 2, strokeColor=color, strokeWidth=1.6, strokeDashArray=trace["dash"]))
            prefix, suffix = f"Axis {trace['axis']} · ", f" · {trace['position']}"
            group = trace["group"] or ""
            if pdfmetrics.stringWidth(prefix + group + suffix, font, 8) > self.width / 2 - 45:
                while group and pdfmetrics.stringWidth(prefix + group + "…" + suffix, font, 8) > self.width / 2 - 45:
                    group = group[:-1]
                group += "…"
            text(lx + 30, ly, prefix + group + suffix)


def repeatability_report_data(doc, result):
    samples = repeatability_samples(doc, result)
    if not samples:
        return None
    length_unit, error_unit, factor = UNITS[result.unit_system or METRIC]
    # The Model allows one method across all axes. Older snapshots predate the
    # selector and report the original primary method, R (2s).
    method = samples[0][0].get("method", TWO_SIGMA)
    summary_rows = []
    measurements = []
    count = max(position["count"] for position, _ in samples)
    for index, (position, values) in enumerate(samples, 1):
        reference = position["reference_position"]
        repeatability = repeatability_result(values, method)
        limit = fixed(position["rmpe"], 2)
        summary_rows.append([reference, len(values), fixed(repeatability * factor, 2), limit])
        measurements.append([index, reference, *map(decimal_text, values), *([""] * (count - len(values))), limit])
    measurement_headers = ["No.", "Nominal Position", *(f"Reading {i}" for i in range(1, count + 1)), "RMPE"]
    # Keep longer studies readable on A4. Repeat the position and limit in each
    # horizontal block so it can be read on its own if it flows to another page.
    block_width = 6
    measurement_tables = []
    for start in range(2, count + 2, block_width):
        end = min(start + block_width, count + 2)
        measurement_tables.append({
            "headers": [*measurement_headers[:2], *measurement_headers[start:end], measurement_headers[-1]],
            "rows": [[*row[:2], *row[start:end], row[-1]] for row in measurements],
        })
    position_label = "Corrected positions" if calculation_method(result) == LENGTH_METHOD else "Nominal heights"
    return {
        "measurement_caption": f"{position_label} and readings in {length_unit}. RMPE in {error_unit}.",
        "summary_headers": [f"Position ({length_unit})", "Readings", f"{METHOD_LABELS[method]} ({error_unit})",
                            f"RMPE ({error_unit})"],
        "summary_rows": summary_rows,
        "measurement_tables": measurement_tables,
        # Installed copies of earlier starter formats still use these keys.
        "measurement_headers": measurement_headers,
        "measurement_rows": measurements,
    }


def axis_measurement_elements(doc, result, current_format, metrology, *, build_table, build_details):
    specifications, readings, headers, rows, widths = axis_measurement_data(doc, result, current_format, metrology)
    elements = []
    if specifications:
        if (result.thermal_expansion or "").strip():
            label, value = specifications[-1]
            specifications[-1] = (label, InlineSpec(value))
        elements.extend([build_details(specifications), Spacer(1, 6)])
    elements.append(DeviationPlot(readings, result, metrology, error_display_v2=bool(doc.get("error_display_precision_v2"))))
    if result.mpe_base_um not in (None, ""):
        elements.extend([p("Dashed lines show maximum permissible error limits.", 8), Spacer(1, 5)])
    elements.append(build_table(headers, rows, widths))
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
    while pdfmetrics.stringWidth(text + "…", PRINT_FONTS[bool(bold)], size) > available_width:
        text = text[:-1]
    content = p(text.rstrip() + "…", size, bold, color)
    return content, content.wrap(available_width, max_height)[1]


def compact_issuer_address(address):
    lines = (line.strip().rstrip(", \t") for line in (address or "").splitlines())
    return " · ".join(line for line in lines if line)


def sticker_pdf(doc, verification_url):
    out = BytesIO()
    width, height = STICKER_SIZE
    c = canvas.Canvas(out, pagesize=STICKER_SIZE, initialFontName=REGULAR)
    c.setTitle(f"Calibration Sticker {doc.certificate_number}")
    c.setFillColor(INK)
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.rect(2, 2, width - 4, height - 4)
    issuer, used = fitted_text(doc.issuer_name, width - 12, STICKER_TITLE_PT, 16, bold=True)
    issuer.style.alignment = 1
    issuer.drawOn(c, 6, height - 10 - used / 2)
    top = height - 20
    bottom = 24
    qr_width = 77
    label_width = 73
    cut = width - qr_width - 2
    step = (top - bottom) / 7
    c.line(2, top, width - 2, top)
    c.line(2, bottom, width - 2, bottom)
    c.line(cut, bottom, cut, top)
    c.line(label_width, bottom, label_width, top)
    rows = [
        ("Customer", doc.customer_name), ("Certificate No.", doc.certificate_number),
        ("OEM Serial No.", doc.oem_serial), ("Asset Tag / ID", doc.asset_tag),
        ("Calibration Date", pdf_date(doc.calibration_date)), ("Next Due On", pdf_date(doc.due_date)),
        ("Calibrated By", doc.calibrated_by),
    ]
    for i, (label, value) in enumerate(rows):
        y = top - (i + 1) * step
        c.line(2, y, cut, y)
        c.setFont(BOLD, STICKER_TEXT_PT)
        c.drawString(5, y + (step - STICKER_TEXT_PT) / 2 + 1, label)
        content, used = fitted_text(value, cut - label_width - 7, STICKER_TEXT_PT, step - 1)
        content.drawOn(c, label_width + 3, y + (step - used) / 2)
    size = min(qr_width, top - bottom) - 8
    qr_widget(verification_url, size, font=REGULAR).drawOn(
        c, cut + (qr_width - size) / 2, bottom + (top - bottom - size) / 2,
    )
    address = compact_issuer_address(doc.issuer_address)
    issuer_address, used = fitted_text(address, width - 12, STICKER_ADDRESS_PT, 19)
    issuer_address.style.alignment = 1
    issuer_address.drawOn(c, 6, (bottom - used) / 2)
    c.showPage()
    c.save()
    return out.getvalue()
