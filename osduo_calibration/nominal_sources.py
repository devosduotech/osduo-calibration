import json
from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from osduo_calibration.calculations import decimal_text, decimal_value

DIRECT_MATCH_TOLERANCE = Decimal("0.000001")
SUGGESTION_BATCH_SIZE = 25


def parse_sources(value):
    try:
        entries = json.loads(value or "[]")
    except (TypeError, ValueError):
        entries = None
    if not isinstance(entries, list) or not entries or any(
        not isinstance(entry, list) or len(entry) != 4 or not all(isinstance(field, str) and field for field in entry)
        for entry in entries
    ):
        raise ValueError(_("Select a master reading or a combination of master readings."))
    return entries


def resolve_nominal_source(nominal, entries, masters, direct_by_master, unit_system, *, allow_combination=True):
    target = decimal_value(nominal, _("Nominal size"))
    if not allow_combination and len(entries) > 1:
        raise ValueError(_("Squareness requires an exact master height, not a combination."))
    selected = {}
    for name, nominal_size, cert_no, cal_date in entries:
        size = decimal_value(nominal_size, _("Component nominal size"))
        if (name, size) in selected:
            raise ValueError(_("Select each physical master reading only once per combination."))
        if name not in masters:
            raise ValueError(_("Assign every selected Calibration Master to this axis."))
        master = masters[name]
        if master.unit_system != unit_system:
            raise ValueError(_("The Calibration Master and the axis must use the same unit system."))
        if cert_no != master.certificate_number or not master.calibration_date or cal_date != str(getdate(master.calibration_date)):
            raise ValueError(_("The selected master revision changed. Reload its readings in Draft."))
        if size not in direct_by_master[name]:
            raise ValueError(_("Nominal size {0} is no longer on master {1}. Reload its readings in Draft.")
                             .format(decimal_text(size), name))
        selected[name, size] = direct_by_master[name][size]
    total = sum(size for _, size in selected)
    if (len(selected) == 1 and abs(total - target) > DIRECT_MATCH_TOLERANCE) or (
        len(selected) > 1 and total != target
    ):
        raise ValueError(_("Selected master sizes must total the Model nominal size {0}.").format(decimal_text(target)))
    error = decimal_text(sum(selected.values()))
    decimal_value(error, _("Combined self error"), places=14)
    multiple_masters = len({name for name, _ in selected}) > 1
    ordered = sorted(selected, key=lambda component: (component[1], component[0]))
    return {
        "nominal_mm": decimal_text(target),
        "self_error_length": error,
        "source_calibration_master": entries[0][0],
        "combination": " + ".join(
            f"{name}: {decimal_text(size)}" if multiple_masters else decimal_text(size) for name, size in ordered
        ) if len(entries) > 1 else "",
    }


def suggested_stacks(target, sizes, *, limit=12):
    """Return candidate indices for distinct physical two- and three-block stacks."""
    by_size = defaultdict(list)
    for index, size in enumerate(sizes):
        by_size[size].append(index)
    matches = []

    def following(size, index):
        indices = by_size.get(size, ())
        for offset in range(bisect_right(indices, index), len(indices)):
            yield indices[offset]

    for index, size in enumerate(sizes):
        for other in following(target - size, index):
            matches.append([index, other])
            if len(matches) == limit:
                return matches
    # Suggestions are not exhaustive; cap work for large catalogs. The manual
    # picker can still select any blocks or a stack longer than three.
    checks = 0
    for index, first in enumerate(sizes):
        for second in range(index + 1, len(sizes)):
            if checks >= 50_000:
                return matches
            checks += 1
            for third in following(target - first - sizes[second], second):
                matches.append([index, second, third])
                if len(matches) == limit:
                    return matches
    return matches


@frappe.whitelist()
def suggest_nominal_stacks(nominal: str, sizes: str):
    # Suggestions use only sizes already visible in the picker. Every selection
    # is verified separately against the current, permission-checked masters.
    try:
        return _suggest_nominal_stacks([nominal], sizes)[0]
    except ValueError as error:
        frappe.throw(str(error))


@frappe.whitelist()
def suggest_nominal_stacks_batch(nominals: str, sizes: str):
    try:
        targets = json.loads(nominals)
        if not isinstance(targets, list) or len(targets) > SUGGESTION_BATCH_SIZE:
            raise ValueError(_("Provide up to {0} nominal sizes per suggestion request.").format(SUGGESTION_BATCH_SIZE))
        return _suggest_nominal_stacks(targets, sizes)
    except ValueError as error:
        frappe.throw(str(error))


def _suggest_nominal_stacks(targets, sizes):
    values = json.loads(sizes)
    if not isinstance(values, list):
        raise ValueError(_("Provide a list of candidate sizes."))
    # Keep candidate positions aligned with the Desk options, including
    # duplicate sizes from different physical Masters.
    candidates = [decimal_value(size, _("Component nominal size")) for size in values]
    return [suggested_stacks(decimal_value(target, _("Nominal size")), candidates) for target in targets]


def _preview_sources(selections, unit_system):
    names = {entry[0] for _nominal, entries in selections for entry in entries}
    masters = {name: frappe.get_doc("Calibration Master", name) for name in sorted(names)}
    for master in masters.values():
        master.check_permission("read")
        master.require_usable_for_calibration()
    direct = {name: master.validate_reading_rows() for name, master in masters.items()}
    return [resolve_nominal_source(nominal, entries, masters, direct, unit_system)
            for nominal, entries in selections]


@frappe.whitelist()
def preview_nominal_source(nominal: str, sources: str, unit_system: str):
    try:
        return _preview_sources([(nominal, parse_sources(sources))], unit_system)[0]
    except ValueError as error:
        frappe.throw(str(error))


@frappe.whitelist()
def preview_nominal_sources(selections: str, unit_system: str):
    try:
        values = json.loads(selections)
        if not isinstance(values, list) or any(
            not isinstance(item, list) or len(item) != 2 or not all(isinstance(value, str) for value in item)
            for item in values
        ):
            raise ValueError(_("Provide nominal sizes and their selected master sources."))
        return _preview_sources([(nominal, parse_sources(sources)) for nominal, sources in values], unit_system)
    except ValueError as error:
        frappe.throw(str(error))
