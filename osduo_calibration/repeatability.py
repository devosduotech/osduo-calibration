from decimal import localcontext

from osduo_calibration.calculations import decimal_text, decimal_value


DEFAULT_REPEAT_COUNT = 10
MIN_REPEAT_COUNT = 3
MAX_REPEAT_COUNT = 1000
MAX_STUDY_POSITIONS = 3


def study_position(row):
    count = row.get("repeatability_count")
    count = decimal_value(DEFAULT_REPEAT_COUNT if count in (None, "") else count, "Repeatability reading count", places=0)
    if count < MIN_REPEAT_COUNT:
        raise ValueError(f"Repeatability requires at least {MIN_REPEAT_COUNT} readings per position.")
    if count > MAX_REPEAT_COUNT:
        raise ValueError(f"The repeatability grid supports up to {MAX_REPEAT_COUNT} readings per position.")
    limit = decimal_value(row.get("repeatability_rmpe"), "Repeatability MPE")
    if limit <= 0:
        raise ValueError("Repeatability MPE must be greater than zero.")
    return {
        "nominal_size": decimal_text(decimal_value(row.nominal_size, "Nominal size")),
        "count": int(count),
        "rmpe": decimal_text(limit),
    }


def model_repeatability_plan(model, axis_count):
    plan = {}
    for axis in range(1, axis_count + 1):
        points = []
        for row in model.get(f"axis_{axis}_nominal_sizes"):
            if row.get("repeatability") in (1, "1"):
                try:
                    points.append(study_position(row))
                except ValueError as error:
                    raise ValueError(f"Axis {axis}, nominal size row {row.idx}: {error}") from error
            if len(points) > MAX_STUDY_POSITIONS:
                raise ValueError(f"Axis {axis}: enable repeatability at no more than {MAX_STUDY_POSITIONS} positions.")
        if points:
            plan[str(axis)] = points
    return plan


def repeatability_slots(plan):
    for axis, positions in plan.items():
        for position in positions:
            for sequence in range(1, position["count"] + 1):
                yield int(axis), position["nominal_size"], sequence


def repeatability_statistics(values):
    """Return 2s (sample standard deviation) and range in the input unit."""
    if len(values) < MIN_REPEAT_COUNT:
        raise ValueError(f"Repeatability requires at least {MIN_REPEAT_COUNT} values.")
    with localcontext() as context:
        context.prec = 40
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
        return 2 * variance.sqrt(), max(values) - min(values)
