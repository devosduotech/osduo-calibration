from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


HEIGHT = "Height"
SQUARENESS = "Frontal Squareness"
AXES = ("X Axis", "Z Axis")
GROUPS = (HEIGHT, SQUARENESS, *AXES)
LENGTH_METHOD = "Length"
SQUARENESS_METHOD = "Squareness"
METHODS = (LENGTH_METHOD, SQUARENESS_METHOD)
MAX_AXES = 6
MAX_GROUPS_PER_AXIS = 3
READINGS_BY_AXIS = {axis: "readings" if axis == 1 else f"axis_{axis}_readings" for axis in range(1, MAX_AXES + 1)}
METRIC = "Metric"
INCHES = "Inches"
# Older certificates have no Unit System and were always measured in metric.
UNITS = {
    METRIC: ("mm", "µm", 1_000),
    INCHES: ("in", "µin", 1_000_000),
}


def physical_axis(slot):
    """Slots 1–6 retain the original identities; higher slots share their physical grids."""
    return (slot - 1) % MAX_AXES + 1 if slot else 0


def reading_slot(row, axis):
    return row.get("measurement_slot") or axis


def group_readings(doc, slot):
    axis = physical_axis(slot)
    return [row for row in (doc.get(READINGS_BY_AXIS[axis]) or []) if reading_slot(row, axis) == slot]


def assignment_matches(assignment, result):
    return (
        assignment.axis_number == physical_axis(result.axis_number)
        and (not result.get("physical_axis_no") or
             assignment.get("measurement_group_link") == result.get("measurement_group_link"))
    )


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


def decimal_text(number):
    return format(number.normalize(), "f") if number else "0"


def reading_values(row, group, unit_system=METRIC, *, optional_series=False, squareness_length_input=False):
    def read(value, label, places=8, *, optional=False):
        if value is None or not str(value).strip():
            if optional:
                return None
            raise ValueError(f"{label} is required.")
        return decimal_value(value, label, places)

    squareness = group in (SQUARENESS, SQUARENESS_METHOD)
    position = read(row.nominal_mm, "Measurement height" if squareness else "Nominal size")
    if position < 0:
        raise ValueError("Nominal position must be zero or greater.")
    correction = read(row.self_error_length, "Self error", places=14)
    first = read(row.series_1, "Series 1 / measured squareness")
    if squareness:
        if row.series_2 not in (None, "") or row.series_3 not in (None, ""):
            raise ValueError("Enter the measured squareness in Series 1 and clear Series 2 and 3.")
        # Position is the reference height. The nominal squareness error is
        # zero, so only the height-specific correction is subtracted.
        if squareness_length_input:
            return position, first, (first - correction) * UNITS[unit_system][2]
        # Older certificates stored the instrument reading directly in µm/µin.
        return position, None, first - correction * UNITS[unit_system][2]

    second = read(row.series_2, "Series 2", optional=optional_series)
    third = read(row.series_3, "Series 3", optional=optional_series)
    measured = [value for value in (first, second, third) if value is not None]
    average = sum(measured) / len(measured)
    deviation = average - position - correction
    return position, average, deviation * UNITS[unit_system][2]


def calculation_method(result):
    # Historical issued rows have only the standard group label.
    return result.get("calculation_method") or (SQUARENESS_METHOD if result.measurement_group == SQUARENESS else LENGTH_METHOD)


def requires_mpe(result):
    return result.group_requires_mpe if result.get("calculation_method") else result.measurement_group in (HEIGHT, SQUARENESS)


def legacy_self_error_in_length(value, unit_system):
    correction = decimal_value(value, "Archived self error") / UNITS[unit_system][2]
    return format(correction, "f")


def report_precision(unit_system):
    return 5 if unit_system == INCHES else 4


def error_precision(unit_system):
    return 3 if unit_system == INCHES else 2


def summary(values, precision=2):
    quantum = Decimal(1).scaleb(-precision)
    minimum = min(values).quantize(quantum, rounding=ROUND_HALF_UP)
    maximum = max(values).quantize(quantum, rounding=ROUND_HALF_UP)
    return minimum, maximum, abs(maximum - minimum)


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
