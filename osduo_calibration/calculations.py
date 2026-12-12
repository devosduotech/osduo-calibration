from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


HEIGHT = "Height"
SQUARENESS = "Frontal Squareness"
AXES = ("X Axis", "Z Axis")
GROUPS = (HEIGHT, SQUARENESS, *AXES)
METRIC = "Metric"
INCHES = "Inches"
# Older certificates have no Unit System and were always measured in metric.
UNITS = {
    METRIC: ("mm", "µm", 1_000),
    INCHES: ("in", "µin", 1_000_000),
}


def decimal_value(value, label, places=8):
    try:
        number = Decimal(str(value).strip())
        if not number.is_finite() or abs(number) > 1_000_000 or number.as_tuple().exponent < -places:
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError(
            f"{label} must be a finite number with up to {places} decimal places and a magnitude of at most 1,000,000."
        ) from None
    return number


def reading_values(row, group, unit_system=METRIC):
    position = decimal_value(row.nominal_mm, "Nominal position")
    if position < 0:
        raise ValueError("Nominal position must be zero or greater.")
    correction = decimal_value(row.self_error_length, "Self error", places=14)
    first = decimal_value(row.series_1, "Series 1 / measured squareness")
    if group == SQUARENESS:
        if row.series_2 not in (None, "") or row.series_3 not in (None, ""):
            raise ValueError("Enter the measured squareness in Series 1 and clear Series 2 and 3.")
        # Squareness Series 1 remains in the axis's error unit.
        return position, None, first - correction * UNITS[unit_system][2]

    second = decimal_value(row.series_2, "Series 2")
    third = decimal_value(row.series_3, "Series 3")
    average = (first + second + third) / 3
    deviation = abs(average - position + correction)
    return position, average, deviation * UNITS[unit_system][2]


def legacy_self_error_in_length(value, group, unit_system):
    correction = decimal_value(value, "Archived self error") / UNITS[unit_system][2]
    # Length readings formerly subtracted the old field rather than adding it.
    return format(correction if group == SQUARENESS else -correction, "f")


def round_report(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def summary(values):
    minimum = round_report(min(values))
    maximum = round_report(max(values))
    return minimum, maximum, maximum - minimum


def mpe_values(row):
    if row.mpe_base_um in (None, ""):
        if row.mpe_divisor not in (None, ""):
            raise ValueError("Enter the MPE constant when using a divisor.")
        return None, None
    base = decimal_value(row.mpe_base_um, "MPE constant")
    divisor = (
        decimal_value(row.mpe_divisor, "MPE divisor")
        if row.mpe_divisor not in (None, "") else None
    )
    if base < 0 or (divisor is not None and divisor < Decimal("0.01")):
        raise ValueError("MPE constant must be nonnegative and any divisor must be at least 0.01.")
    return base, divisor
