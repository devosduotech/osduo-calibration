from decimal import localcontext

from osduo_calibration.calculations import decimal_text, decimal_value
from osduo_calibration.model_groups import model_studies


DEFAULT_REPEAT_COUNT = 10
MIN_REPEAT_COUNT = 3
MAX_REPEAT_COUNT = 1000
MAX_STUDY_POSITIONS = 3
TWO_SIGMA = "2s"
RANGE = "range"
METHOD_LABELS = {TWO_SIGMA: "Repeatability R (2s)", RANGE: "Range (Max − Min)"}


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
        "method": RANGE if row.get("repeatability_use_range") in (1, "1") else TWO_SIGMA,
    }


def model_repeatability_plan(model, axis_count):
    plan = {}
    legacy_method = None
    grouped = len(model.axis_configurations) > axis_count
    for slot, setup, nominal_rows in model_studies(model):
        axis = setup.axis_no or setup.idx
        method = None if grouped else legacy_method
        points = []
        for row in nominal_rows:
            if row.get("repeatability") in (1, "1"):
                try:
                    point = study_position(row)
                    if method is not None and point["method"] != method:
                        raise ValueError("Use the same repeatability method for all enabled positions in this measurement group."
                                         if grouped else
                                         "Use the same repeatability method for all enabled positions on this Model.")
                    method = point["method"]
                    points.append(point)
                except ValueError as error:
                    raise ValueError(f"Axis {axis}, nominal size row {row.idx}: {error}") from error
            if len(points) > MAX_STUDY_POSITIONS:
                raise ValueError(f"Axis {axis}: enable repeatability at no more than {MAX_STUDY_POSITIONS} positions.")
        if points:
            plan[str(slot)] = points
            legacy_method = method
    return plan


def repeatability_slots(plan):
    for axis, positions in plan.items():
        for position in positions:
            for sequence in range(1, position["count"] + 1):
                yield int(axis), position["nominal_size"], sequence


def repeatability_result(values, method):
    """Calculate the selected repeatability result in the input unit."""
    if len(values) < MIN_REPEAT_COUNT:
        raise ValueError(f"Repeatability requires at least {MIN_REPEAT_COUNT} values.")
    with localcontext() as context:
        context.prec = 40
        if method == RANGE:
            return max(values) - min(values)
        if method != TWO_SIGMA:
            raise ValueError("Unknown repeatability method.")
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / (len(values) - 1)
        return 2 * variance.sqrt()
