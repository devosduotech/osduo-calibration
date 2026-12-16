from collections import defaultdict

from osduo_calibration.calculations import MAX_AXES, MAX_GROUPS_PER_AXIS


def configured_groups(model):
    groups = defaultdict(dict)
    for row in model.axis_configurations:
        axis = row.axis_no or row.idx
        if not 1 <= axis <= model.measuring_axes:
            raise ValueError("Each configuration row needs an Axis No. from 1 to Measuring Axes.")
        link = row.measurement_group_link
        if not link:
            raise ValueError(f"Select a Measurement Group for Axis {axis}.")
        if link in groups[axis]:
            raise ValueError(f"Axis {axis}: select each Measurement Group only once.")
        if len(groups[axis]) >= MAX_GROUPS_PER_AXIS:
            raise ValueError(f"Axis {axis}: configure at most {MAX_GROUPS_PER_AXIS} measurement groups.")
        groups[axis][link] = row
    if set(groups) != set(range(1, model.measuring_axes + 1)):
        raise ValueError("Configure at least one measurement group for every measuring axis.")
    return groups


def model_studies(model):
    """Yield the stable certificate slot and that group's Model nominal rows."""
    if any(model.get(f"axis_{axis}_nominal_sizes") for axis in range(model.measuring_axes + 1, MAX_AXES + 1)):
        raise ValueError("Remove nominal sizes from axes that are not configured.")
    for axis, groups in sorted(configured_groups(model).items()):
        points = defaultdict(list)
        for point in model.get(f"axis_{axis}_nominal_sizes"):
            link = point.measurement_group_link
            if not link and len(groups) == 1:
                link = next(iter(groups))
            if link not in groups:
                raise ValueError(f"Axis {axis}, nominal size row {point.idx}: select a configured Measurement Group.")
            points[link].append(point)
        for index, (link, row) in enumerate(groups.items()):
            yield axis + index * MAX_AXES, row, points[link]
