import json
import re
from bisect import bisect_left
from html import unescape
from secrets import token_urlsafe

import frappe
from frappe import _
from frappe.contacts.doctype.address.address import get_address_display, get_default_address
from frappe.model.document import Document
from frappe.model.naming import get_default_naming_series, make_autoname, validate_name
from frappe.utils import add_days, add_years, get_fullname, getdate, nowdate
from frappe.utils.data import strip_html
from frappe.utils.html_utils import sanitize_html

from osduo_calibration.calculations import (
    GROUPS, LENGTH_METHOD, MAX_AXES, MAX_GROUPS_PER_AXIS, METHODS, METRIC, READINGS_BY_AXIS, UNITS, calculation_method,
    decimal_text, decimal_value, legacy_self_error_in_length, error_precision, mpe_values, reading_values,
    assignment_matches, group_readings, physical_axis, reading_slot, requires_mpe, summary,
)
from osduo_calibration.device_catalog import (
    MODEL_AXIS_FIELDS, MODEL_GROUP_FIELDS, MODEL_HEADER_FIELDS, MODEL_MPE_FIELDS, find_legacy_model,
    get_certificate_model_setup,
)
from osduo_calibration.device_references import (
    ACCREDITATION_FIELDS, AXIS_REFERENCE_FIELDS, CATALOGS, LEGACY_LABELS,
    read_device_type, read_reference,
)
from osduo_calibration.letterhead import company_branding_snapshot, get_letter_head, image_snapshot, letter_head_snapshot
from osduo_calibration.measurement_groups import model_group_snapshot
from osduo_calibration.model_groups import model_studies
from osduo_calibration.nominal_sources import DIRECT_MATCH_TOLERANCE, parse_sources, resolve_nominal_source
from osduo_calibration.repeatability import model_repeatability_plan, repeatability_slots
from osduo_calibration.workflow import (
    CANCELLED, DOCTYPE, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, RETURN, SEND,
    require_role, require_workflow_action,
)

MASTER_SNAPSHOT_FIELDS = {
    "master_name_snapshot": "master_name",
    "master_serial_no_snapshot": "serial_number",
    "master_certificate_no_snapshot": "certificate_number",
    "master_calibration_date_snapshot": "calibration_date",
    "master_next_due_date_snapshot": "next_due_date",
}
CERTIFICATE_READING_TABLES = (*READINGS_BY_AXIS.values(), "repeatability_readings")
REFERENCE_READING_FIELDS = ("nominal_mm", "self_error_length", "combination")


class CalibrationCertificate(Document):
    def before_naming(self):
        self.series_document_id = 1
        self.validate_certificate_series()

    def autoname(self):
        self.name = self.next_certificate_series_number()

    def set_new_name(self, force=False, set_name=None, set_child_names=True):
        if self.flags.name_set and not force:
            return
        super().set_new_name(force=force, set_name=set_name, set_child_names=set_child_names)
        if not set_name and self.amended_from:
            original = frappe.get_value(self.doctype, self.amended_from,
                                        ["series_document_id", "certificate_number", "amended_from"], as_dict=True)
            # Standard amendments of pre-series Desk IDs use the old printed
            # number as their readable base instead of inheriting a hash.
            if original and not original.series_document_id:
                old_base = self.amended_from.rsplit("-", 1)[0] if original.amended_from else self.amended_from
                base, _, suffix = self.name.rpartition("-")
                if base == old_base and suffix.isdigit() and original.certificate_number:
                    self.name = validate_name(self.doctype, f"{original.certificate_number}-{suffix}")

    def before_validate(self):
        if self.is_new():
            today = nowdate()
            self.calibration_date = self.calibration_date or today
            self.issue_date = self.issue_date or today
        if not self.calibration_date:
            return

        previous = self.get_doc_before_save()
        followed_default = (
            previous and previous.calibration_date and self.due_date
            and getdate(previous.calibration_date) != getdate(self.calibration_date)
            and getdate(self.due_date) == default_due_date(previous.calibration_date)
        )
        if not self.due_date or followed_default:
            self.due_date = default_due_date(self.calibration_date)

    def validate(self):
        self.validate_workflow_action()
        previous = self.get_doc_before_save()
        if previous and previous.workflow_state == PENDING and self.workflow_state == DRAFT:
            # Desk reloads the saved document for this transition. Allow the
            # manager to return records that now fail a master validation.
            return
        self.certificate_number = None
        self.signed_deviation = 1
        self.report_precision_v2 = 1
        self.metrology_precision = 1
        self.error_display_precision_v2 = 1
        if previous:
            self.squareness_length_input = previous.squareness_length_input
        elif self.amended_from:
            self.squareness_length_input = frappe.db.get_value(
                self.doctype, self.amended_from, "squareness_length_input",
            )
        else:
            self.squareness_length_input = 1
        self.validate_dates()
        if previous:
            self.series_document_id = previous.series_document_id
            if self.series_document_id and self.naming_series != previous.naming_series:
                frappe.throw(_("The Naming Series cannot change after the document ID is assigned."))
        if not previous or not self.series_document_id:
            if not previous or self.naming_series != previous.naming_series:
                self.validate_certificate_series()
        self.apply_customer_instrument(previous)
        order = self.validate_sales_order()
        if order:
            self.customer = self.customer or order.customer
            self.company = order.company
            self.address = self.address or order.customer_address
            self.customer_reference = order.po_no
        if not self.company:
            frappe.throw(_("Select an issuing Company."))
        if self.is_new() and not self.calibrated_by_user and ENGINEER in frappe.get_roles():
            self.calibrated_by_user = frappe.session.user
        self.validate_calibrator()
        company = frappe.get_doc("Company", self.company)
        company.check_permission("read")
        if self.company_address:
            self.read_company_address(self.company_address)
        self.set_letter_head(company, previous)
        self.set_customer_snapshots()
        self.validate_sales_invoice()
        if self.docstatus == 0:
            self.calibrated_by = None
            self.authorized_by = None
            self.authorized_user = None
            self.verification_token = None
            self.issuer_name = None
            self.issuer_address = None
        if self.is_new() and self.amended_from:
            map_legacy_axes(self)
            self.link_archived_references()
        self.set_device_snapshots()
        self.set_device_defaults(previous)
        for field in LEGACY_LABELS.values():
            self.set(field, previous.get(field) if previous else None)
        if not 1 <= (self.measuring_axes or 0) <= MAX_AXES:
            frappe.throw(_("Enter between 1 and {0} measuring axes.").format(MAX_AXES))
        grouped = any(row.physical_axis_no for row in self.results)
        slots = {row.axis_number or row.idx for row in self.results}
        if any(not 1 <= slot <= (MAX_AXES * MAX_GROUPS_PER_AXIS if grouped else self.measuring_axes) for slot in slots):
            frappe.throw(_("Use only the measurement setups provided by the Model."))
        if {physical_axis(slot) for slot in slots} != set(range(1, self.measuring_axes + 1)):
            frappe.throw(_("Configure every physical measuring axis."))
        if not grouped and len(self.results) != self.measuring_axes:
            frappe.throw(_("Enter exactly one measurement setup row per measuring axis."))
        if any(self.get(table) for axis, table in READINGS_BY_AXIS.items() if axis > self.measuring_axes):
            frappe.throw(_("Remove readings from axes that are not configured on this Model."))
        plan = self.set_nominal_plan(previous)
        axes = set()
        approving = self.docstatus == 1 or self.workflow_state == PENDING
        self.validate_repeatability(previous, approving)
        previous_setup = (
            {row.axis_number or row.idx: row for row in previous.results}
            if previous and previous.device_model == self.device_model else {}
        )
        saved_readings = (
            {reading.name: reading for table in READINGS_BY_AXIS.values() for reading in previous.get(table)}
            if previous else {}
        )
        for axis, table in READINGS_BY_AXIS.items():
            for reading in self.get(table):
                slot = reading_slot(reading, axis)
                old = saved_readings.get(reading.name)
                if (slot not in slots or physical_axis(slot) != axis or (not grouped and slot != axis)
                        or (old and (old.parentfield != table or reading_slot(old, axis) != slot))):
                    frappe.throw(_("A saved reading cannot be moved to another axis or measurement group."))
        additional = self.additional_masters_by_axis()
        old_additional = previous.additional_masters_by_axis() if previous_setup else {}
        master_names = {row.calibration_master for row in self.results if row.calibration_master}
        master_names.update(name for assignments in additional.values() for name in assignments)
        # Certificates can share masters across axes. Acquire all issuance
        # locks in the same order even if axes or assignment rows are reversed.
        masters = {name: frappe.get_doc("Calibration Master", name, for_update=approving)
                   for name in sorted(master_names)}
        for master in masters.values():
            master.check_permission("read")
        direct = {name: master.validate_reading_rows() for name, master in masters.items()} if plan else {}
        ordered = {table: [] for table in READINGS_BY_AXIS.values()}
        for index, row in enumerate(self.results, 1):
            axis = row.axis_number or index
            if axis in axes or not 1 <= physical_axis(axis) <= self.measuring_axes:
                frappe.throw(_("Use each measurement setup only once."))
            row.axis_number = axis
            axes.add(axis)
            group = row.measurement_group
            row.unit_system = row.unit_system or METRIC
            if row.unit_system not in UNITS:
                frappe.throw(_("Select Metric or Inches for Axis {0}.").format(axis))
            table = READINGS_BY_AXIS[physical_axis(axis)]
            readings = group_readings(self, axis)
            if plan:
                try:
                    existing = {decimal_value(reading.nominal_mm, _("Nominal size")) for reading in readings}
                except ValueError as error:
                    frappe.throw(_("Axis {0}: {1}").format(axis, error))
                for size in plan[str(axis)]:
                    if decimal_value(size, _("Nominal size")) not in existing:
                        readings.append(self.append(table, {"nominal_mm": size, "measurement_slot": axis if grouped else 0}))
            new_readings = []
            for reading in readings:
                old_reading = saved_readings.get(reading.name)
                if old_reading and old_reading.parentfield != table:
                    frappe.throw(_("Clear the saved readings for Axis {0} before moving them to another axis.")
                                 .format(axis))
                if old_reading and plan and old_reading.nominal_mm != reading.nominal_mm:
                    frappe.throw(_("Axis {0}: the Device Model supplies the Nominal Size.").format(axis))
                if old_reading and not plan:
                    if any((reading.get(field) or "") != (old_reading.get(field) or "") for field in REFERENCE_READING_FIELDS):
                        frappe.throw(_("Axis {0}: Nominal Size, Self Error, and Combination are read-only. "
                                           "Clear and reload the readings from the Calibration Master.").format(axis))
                    if (old_reading.source_calibration_master or "") != (reading.source_calibration_master or ""):
                        frappe.throw(_("Clear the saved readings for Axis {0} before changing their master source or axis.")
                                     .format(axis))
                elif not old_reading:
                    new_readings.append(reading)
            old_setup = previous_setup.get(axis)
            if old_setup and group_readings(previous, axis) and readings:
                if (old_setup.unit_system or METRIC) != row.unit_system:
                    frappe.throw(_(
                        "Remove the saved readings for Axis {0} before changing its unit system. Readings are not converted automatically."
                    ).format(axis))
                saved_names = {reading.name for reading in group_readings(previous, axis) if not reading.source_calibration_master}
                if (not plan and old_setup.calibration_master and old_setup.calibration_master != row.calibration_master
                        and any(reading.name in saved_names for reading in readings)):
                    frappe.throw(_("Clear the saved readings for Axis {0} before changing its Calibration Master.").format(axis))
            try:
                if not (row.calculation_method or group in GROUPS) or calculation_method(row) not in METHODS:
                    raise ValueError("Choose a valid measurement group.")
                if decimal_value(row.uncertainty_um, "Expanded uncertainty") <= 0:
                    raise ValueError("Expanded uncertainty must be greater than zero.")
                if decimal_value(row.coverage_factor, "Coverage factor") <= 0:
                    raise ValueError("Coverage factor must be greater than zero.")
                if not 0 < decimal_value(row.confidence_percent, "Confidence") <= 100:
                    raise ValueError("Confidence must be greater than 0 and at most 100 percent.")
                mpe_values(row)
            except ValueError as error:
                frappe.throw(_("Result row {0}: {1}").format(row.idx, str(error)))
            self.validate_axis_masters(row, additional.get(axis, {}), old_setup, old_additional.get(axis, {}),
                                        readings, new_readings, saved_readings, masters, approving,
                                        plan[str(axis)] if plan else None, direct)
            ordered[table].extend(readings)
            deviations = self.calculate_readings(axis, row, allow_incomplete=bool(plan) and not approving)
            row.minimum_um, row.maximum_um, row.span_um = (
                tuple(map(float, summary(deviations, error_precision(row.unit_system))))
                if deviations else (None, None, None)
            )
        if plan:
            for table, rows in ordered.items():
                self.get(table)[:] = rows
                for index, row in enumerate(rows, 1):
                    row.idx = index
        if self.docstatus == 0 and self.workflow_state == PENDING:
            self.validate_issuance_details()

    def set_nominal_plan(self, previous):
        source = previous
        if not source and self.amended_from:
            source = frappe.get_doc(self.doctype, self.amended_from)
        if source and self.device_model == source.device_model:
            if source.nominal_plan:
                self.nominal_plan = source.nominal_plan
                self.repeatability_plan = source.repeatability_plan
                return json.loads(self.nominal_plan)
            # Keep in-progress readings and amendments of archived certificates
            # on their original workflow, even if the Model now has planned sizes.
            if self.amended_from or any(source.get(table) for table in READINGS_BY_AXIS.values()):
                self.nominal_plan = self.repeatability_plan = None
                return None
        self.repeatability_plan = None
        plan = self.read_model_nominal_plan()
        self.nominal_plan = json.dumps(plan) if plan else None
        return plan

    def read_model_nominal_plan(self):
        model = frappe.get_doc("Calibration Device Model", self.device_model)
        model.check_permission("read")
        try:
            plan = {}
            for slot, setup, points in model_studies(model):
                if not points:
                    raise ValueError(_("Set nominal sizes on the Device Model for Axis {0} · {1} before saving.")
                                     .format(physical_axis(slot), setup.measurement_group_link))
                plan[str(slot)] = [point.nominal_size for point in points]
            repeatability = model_repeatability_plan(model, self.measuring_axes)
        except ValueError as error:
            frappe.throw(str(error))
        self.repeatability_plan = json.dumps(repeatability) if repeatability else None
        return plan

    def validate_repeatability(self, previous, approving):
        slots = dict.fromkeys(repeatability_slots(json.loads(self.repeatability_plan or "{}")))
        units = {row.axis_number or row.idx: UNITS.get(row.unit_system, UNITS[METRIC])[0] for row in self.results}
        saved = {row.name: (row.axis_number, row.nominal_size, row.sequence)
                 for row in previous.repeatability_readings} if previous else {}
        for row in self.repeatability_readings:
            try:
                key = (
                    decimal_value(row.axis_number, _("Axis No."), places=0),
                    decimal_text(decimal_value(row.nominal_size, _("Nominal position"))),
                    decimal_value(row.sequence, _("Reading No."), places=0),
                )
                if key not in slots or slots[key] is not None or (row.name in saved and key != saved[row.name]):
                    raise ValueError(_("Use the repeatability slots supplied by the Device Model, once each."))
                if row.measured_value not in (None, ""):
                    row.measured_value = decimal_text(decimal_value(row.measured_value, _("Repeatability reading")))
                slots[key] = row
            except ValueError as error:
                frappe.throw(_("Repeatability row {0}: {1}").format(row.idx, error))
        ordered = []
        for index, ((axis, nominal, sequence), row) in enumerate(slots.items(), 1):
            if approving and (row is None or row.measured_value in (None, "")):
                frappe.throw(_("Axis {0}, nominal position {1}: enter repeatability reading {2} before approval.")
                              .format(self.study_caption(axis), nominal, sequence))
            if row is None:
                row = self.append("repeatability_readings", {})
            row.update({"axis_number": axis, "nominal_size": nominal, "sequence": sequence,
                        "unit": units[axis], "idx": index})
            ordered.append(row)
        self.repeatability_readings[:] = ordered

    def study_caption(self, slot):
        setup = next((row for row in self.results if row.axis_number == slot), None)
        axis = physical_axis(slot)
        return f"{axis} · {setup.measurement_group}" if setup and setup.physical_axis_no else axis

    def additional_masters_by_axis(self):
        assignments = {}
        for row in self.additional_masters:
            setup = next((result for result in self.results if assignment_matches(row, result)), None)
            if not setup or not row.calibration_master:
                frappe.throw(_("Additional Master row {0}: select a Calibration Master, configured Axis No., and group where required.")
                             .format(row.idx))
            axis = setup.axis_number
            axis_masters = assignments.setdefault(axis, {})
            if row.calibration_master in axis_masters:
                frappe.throw(_("Select each Calibration Master only once per axis (Axis {0}).").format(axis))
            axis_masters[row.calibration_master] = row
        return assignments

    def validate_axis_masters(self, row, additional, old_setup, old_additional, readings, new_readings,
                              saved_readings, masters, approving, nominal_sizes, direct):
        axis, primary = self.study_caption(row.axis_number), row.calibration_master
        assignments = dict(additional)
        previous = dict(old_additional)
        if primary:
            if primary in assignments:
                frappe.throw(_("Select each Calibration Master only once per axis (Axis {0}).").format(axis))
            assignments = {primary: row, **assignments}
        if old_setup and old_setup.calibration_master:
            previous[old_setup.calibration_master] = old_setup
        row.reference_standard_name = None
        for field in MASTER_SNAPSHOT_FIELDS:
            row.set(field, None)
        if not primary:
            row.loaded_master_cert_no = row.loaded_master_cal_date = None
        used_masters = None
        if nominal_sizes is not None:
            used_masters = self.validate_nominal_readings(row, nominal_sizes, readings, assignments, masters,
                                                          direct, approving)
        for reading in readings if used_masters is None else ():
            source = reading.source_calibration_master
            if source and source not in assignments:
                if reading.name in saved_readings:
                    frappe.throw(_("Clear the saved readings for Axis {0} before removing or changing their Calibration Master.")
                                 .format(axis))
                frappe.throw(_("Axis {0} has readings loaded from another Calibration Master. "
                               "Clear those readings before removing or changing their master.").format(axis))
            if not source and not primary and additional:
                frappe.throw(_("Axis {0} has readings without a Calibration Master source. "
                               "Select a primary Master or replace those readings with readings loaded from their Master.")
                             .format(axis))

        # Track revisions per assignment rather than per axis.
        for name in sorted(assignments):
            assignment = assignments[name]
            old = previous.get(name)
            loaded = used_masters.get(name, []) if used_masters is not None else [
                reading for reading in readings if reading.source_calibration_master == name
            ]
            master = masters[name]
            if not loaded:
                assignment.loaded_master_cert_no = assignment.loaded_master_cal_date = None
            elif used_masters is not None:
                assignment.loaded_master_cert_no = master.certificate_number
                assignment.loaded_master_cal_date = master.calibration_date
            if used_masters is None and old and any(reading.name in saved_readings for reading in loaded) and (
                old.loaded_master_cert_no != assignment.loaded_master_cert_no
                or str(old.loaded_master_cal_date or "") != str(assignment.loaded_master_cal_date or "")
            ):
                frappe.throw(_("Clear and reload the readings for Axis {0} before changing the recorded master revision.")
                             .format(axis))
            for field in MASTER_SNAPSHOT_FIELDS:
                assignment.set(field, None)
            if master.readings and master.unit_system not in UNITS:
                frappe.throw(_("The Calibration Master for Axis {0} has readings but no valid unit system.").format(axis))
            if master.unit_system and master.unit_system != row.unit_system:
                frappe.throw(_("The Calibration Master and Axis {0} must use the same unit system.").format(axis))
            new_from_master = [reading for reading in new_readings
                               if (reading.source_calibration_master or primary) == name]
            if used_masters is None and not approving and master.readings and new_from_master and not (
                self.is_new() and self.amended_from
            ):
                self.validate_reference_readings(master, new_from_master, axis)
            if name == primary or (not primary and not row.reference_standard_name):
                row.reference_standard_name = master.master_name
            if approving:
                self.validate_master_traceability(assignment, master, loaded, axis)
                # An edited or removed reference row does not necessarily change
                # the master's certificate number or calibration date.
                readings_to_check = loaded
                if used_masters is None:
                    if master.readings and name == primary:
                        readings_to_check = loaded + [reading for reading in readings if not reading.source_calibration_master]
                    if readings_to_check:
                        self.validate_reference_readings(master, readings_to_check, axis)
                if self.docstatus == 1:
                    for field, master_field in MASTER_SNAPSHOT_FIELDS.items():
                        assignment.set(field, master.get(master_field))
            master.require_usable_for_calibration()

    def validate_nominal_readings(self, result, nominal_sizes, readings, assignments, masters, direct, approving):
        axis = self.study_caption(result.axis_number)
        expected = {decimal_value(size, _("Nominal size")) for size in nominal_sizes}
        seen = set()
        resolved = set()
        used = {}
        axis_masters = {name: masters[name] for name in assignments}
        direct_sources = {}
        if not approving:
            for name, master in axis_masters.items():
                if master.unit_system == result.unit_system and master.certificate_number and master.calibration_date:
                    for size in direct[name]:
                        direct_sources.setdefault(size, [name, decimal_text(size), master.certificate_number,
                                                         str(getdate(master.calibration_date))])
        available = sorted(direct_sources)
        for reading in readings:
            try:
                nominal = decimal_value(reading.nominal_mm, _("Nominal size"))
                if nominal not in expected or nominal in seen:
                    raise ValueError(_("Use each Model nominal size on this axis only once."))
                seen.add(nominal)
                if not reading.master_components:
                    if any(reading.get(field) not in (None, "") for field in (
                        "self_error_length", "combination", "source_calibration_master", "series_1", "series_2", "series_3",
                    )):
                        raise ValueError(_("Select a master source before entering a measurement."))
                    index = bisect_left(available, nominal)
                    neighbors = available[max(0, index - 1):index + 1]
                    match = min(neighbors, key=lambda size: (abs(size - nominal), -size)) if neighbors else None
                    if match is None or abs(match - nominal) > DIRECT_MATCH_TOLERANCE:
                        continue
                    entry = direct_sources[match]
                    reading.master_components = json.dumps([entry])
                    reading.self_error_length = decimal_text(direct[entry[0]][match])
                entries = parse_sources(reading.master_components)
                reference = resolve_nominal_source(
                    reading.nominal_mm, entries, axis_masters, direct, result.unit_system,
                    allow_combination=calculation_method(result) == LENGTH_METHOD,
                )
                if decimal_value(reading.self_error_length, _("Self error"), places=14) != decimal_value(
                    reference["self_error_length"], _("Master self error"), places=14,
                ):
                    raise ValueError(_("The selected master self error changed or does not match. Reload the reading."))
                reading.update(reference)
                for name in {entry[0] for entry in entries}:
                    used.setdefault(name, []).append(reading)
                resolved.add(nominal)
            except ValueError as error:
                frappe.throw(_("Axis {0}, reading row {1}: {2}").format(axis, reading.idx, error))
        if approving and expected != resolved:
            missing = ", ".join(map(decimal_text, sorted(expected - resolved)))
            frappe.throw(_("Axis {0}: enter readings for the missing Model nominal sizes: {1}.").format(axis, missing))
        order = {decimal_value(size, _("Nominal size")): index for index, size in enumerate(nominal_sizes)}
        readings.sort(key=lambda reading: order[decimal_value(reading.nominal_mm, _("Nominal size"))])
        for index, reading in enumerate(readings, 1):
            reading.idx = index
        return used

    def validate_master_traceability(self, row, master, loaded, axis=None):
        axis = axis or self.study_caption(row.axis_number)
        if not ((master.certificate_number or "").strip() and master.calibration_date and master.next_due_date):
            frappe.throw(_(
                "Calibration Master {0} for Axis {1} requires Certificate Number, Calibration Date, and Next Due Date."
            ).format(master.master_name, axis))
        master_date = getdate(master.calibration_date)
        if loaded and (
            not row.loaded_master_cal_date or row.loaded_master_cert_no != master.certificate_number
            or getdate(row.loaded_master_cal_date) != master_date
        ):
            frappe.throw(_(
                "The loaded Calibration Master revision for Axis {0} has changed or was not recorded. "
                "Clear and reload the readings in Draft."
            ).format(axis))
        if not master_date <= getdate(self.calibration_date) <= getdate(master.next_due_date):
            frappe.throw(_(
                "Calibration Master {0} for Axis {1} must be valid on the certificate Calibration Date "
                "(from the master Calibration Date through its Next Due Date, inclusive)."
            ).format(master.master_name, axis))

    def validate_reference_readings(self, master, readings, axis):
        reference = master.reference_readings(include_legacy=True)
        for row in readings:
            try:
                nominal = decimal_value(row.nominal_mm, "Nominal size")
                error = decimal_value(row.self_error_length, "Self error", places=14)
                if reference.get((nominal, row.combination or "")) == error:
                    continue
            except ValueError:
                pass
            frappe.throw(_("Axis {0}, reading row {1}: use the Nominal Size, Self Error, and Combination "
                           "from the selected Calibration Master. Clear and reload the readings in Draft.")
                         .format(axis, row.idx))

    def set_device_snapshots(self):
        if self.is_new() and self.amended_from and not self.device_model:
            self.device_model = find_legacy_model(self)
        if not self.device_model:
            frappe.throw(_("Select a Model."))
        previous = self.get_doc_before_save()
        source = previous
        if not source and self.amended_from:
            source = frappe.get_doc(self.doctype, self.amended_from)
            source.check_permission("read")
        if source and self.device_model == source.device_model:
            self.model_axes_v2 = source.model_axes_v2
            if not self.model_axes_v2:
                # Existing open and amended legacy records retain their setup.
                self.set_brand_snapshot()
                old_axes = {row.axis_number or row.idx: row for row in source.results}
                for row in self.results:
                    row.physical_axis_no = row.measurement_group_link = None
                    old = old_axes.get(row.axis_number or row.idx)
                    if old:
                        for field in (*MODEL_MPE_FIELDS, *MODEL_GROUP_FIELDS):
                            row.set(field, old.get(field))
                    else:
                        row.calculation_method = row.group_requires_mpe = None
                self.fill_missing_model_mpe()
                return
            for field in (*MODEL_HEADER_FIELDS, "instrument_make"):
                self.set(field, source.get(field))
            if not previous:
                for row in self.results:
                    row.axis_number = row.axis_number or row.idx
            old_axes = {row.axis_number: row for row in source.results}
            if len(self.results) != len(old_axes) or set(row.axis_number for row in self.results) != set(old_axes):
                frappe.throw(_("Axis rows are supplied by the selected Model."))
            for row in self.results:
                old = old_axes[row.axis_number]
                if previous and row.name != old.name:
                    frappe.throw(_("Axis rows are supplied by the selected Model."))
                for field in (*MODEL_AXIS_FIELDS, "physical_axis_no", "measurement_group_link"):
                    row.set(field, old.get(field))
            self.fill_missing_model_mpe()
            return
        if self.docstatus != 0 or (self.workflow_state or DRAFT) != DRAFT:
            frappe.throw(_("Change the Model in Draft before submitting for approval."))
        if source:
            old_readings = {row.name for table in CERTIFICATE_READING_TABLES for row in source.get(table)}
            if (not previous and any(self.get(table) for table in CERTIFICATE_READING_TABLES)) or any(
                row.name in old_readings for table in CERTIFICATE_READING_TABLES for row in self.get(table)
            ):
                frappe.throw(_("Confirm the Model change and clear the previous readings before saving."))

        setup = get_certificate_model_setup(self.device_model)
        self.update(setup["header"])
        self.set_brand_snapshot()
        self.model_axes_v2 = 1
        for field in ("measuring_range", "calibration_range", "least_count", "thermal_expansion"):
            self.set(field, None)
        old_results = {row.name for row in source.results} if source else set()
        current = {}
        allowed = {row["axis_number"] for row in setup["axes"]}
        for row in self.results:
            if row.name in old_results:
                continue
            axis = row.axis_number or row.idx
            if axis in current or axis not in allowed:
                frappe.throw(_("Use only the axis numbers provided by the selected Model."))
            current[axis] = row
        self.set("results", [])
        for spec in setup["axes"]:
            row = current.get(spec["axis_number"])
            if row:
                # Calibration Range is engineer-owned even before the first save.
                if row.calibration_range is not None:
                    spec = {**spec, "calibration_range": row.calibration_range}
                row.update(spec)
                self.append("results", row)
            else:
                self.append("results", spec)

    def fill_missing_model_mpe(self):
        # A draft saved before its Model was fully configured can pick up a
        # missing required limit, but never replaces a limit it already has.
        missing = [row for row in self.results if requires_mpe(row) and row.mpe_base_um in (None, "")]
        if not missing:
            return
        model = frappe.get_doc("Calibration Device Model", self.device_model)
        model.check_permission("read")
        for row in missing:
            spec = next((item for item in model.axis_configurations
                         if (item.axis_no or item.idx) == physical_axis(row.axis_number or row.idx)
                         and (not row.measurement_group_link or item.measurement_group_link == row.measurement_group_link)),
                        None)
            if spec and spec.unit_system == row.unit_system:
                group = model_group_snapshot(spec)
                if (group["measurement_group"], group["calculation_method"]) != (
                    row.measurement_group, calculation_method(row)
                ):
                    continue
                for field in MODEL_MPE_FIELDS:
                    row.set(field, spec.get(field))

    def link_archived_references(self):
        for row in self.results:
            if not row.calibration_master and row.reference_standard:
                label = frappe.db.get_value("Calibration Reference Standard", row.reference_standard, "standard_name")
                if label:
                    row.calibration_master = frappe.db.get_value(
                        "Calibration Master", {"master_name": sanitize_html(label)}, "name"
                    )

    def validate_dates(self):
        if not self.calibration_date:
            return
        calibration_date = getdate(self.calibration_date)
        if calibration_date > getdate(nowdate()):
            frappe.throw(_("Calibration date cannot be in the future."))
        if self.issue_date and getdate(self.issue_date) < calibration_date:
            frappe.throw(_("Issue date must be on or after the calibration date."))
        if self.due_date and getdate(self.due_date) <= calibration_date:
            frappe.throw(_("The next due date must be after the calibration date."))

    def validate_certificate_series(self):
        if not self.naming_series:
            self.naming_series = get_default_naming_series(self.doctype)
        options = self.meta.get_naming_series_options()
        if not self.naming_series or self.naming_series not in options:
            frappe.throw(_("Select a configured Calibration Certificate Naming Series."))

    def next_certificate_series_number(self):
        pattern = self.naming_series if "#" in self.naming_series else self.naming_series + ".#####"
        number = make_autoname(pattern, doc=self)
        if frappe.db.exists(self.doctype, {"certificate_number": number}):
            frappe.throw(_("This series would reuse a Certificate Number. Adjust its counter in Document Naming Settings."))
        return number

    def set_letter_head(self, company, previous):
        default_head = company.default_letter_head
        if previous and previous.company != self.company and self.letter_head == previous.letter_head:
            old_default = frappe.db.get_value("Company", previous.company, "default_letter_head")
            if previous.letter_head == old_default:
                self.letter_head = None
        self.letter_head = self.letter_head or default_head
        if self.letter_head and not (company.get("custom_header_html") or "").strip():
            get_letter_head(self.letter_head)
        self.letter_head_text = self.letter_head_image_snapshot = self.letter_head_image_align = None
        self.letter_footer_text = self.letter_footer_image_snapshot = self.letter_footer_image_align = None
        self.branding_v2 = 0
        self.nabl_logo_snapshot = None

    def calculate_readings(self, axis, result, *, allow_incomplete=False):
        deviations = []
        group, unit_system = result.measurement_group, result.unit_system
        for row in group_readings(self, axis):
            try:
                if allow_incomplete and all(row.get(field) in (None, "") for field in ("series_1", "series_2", "series_3")):
                    row.average_mm = row.deviation_um = row.deviation_length = None
                    continue
                if row.measurement_group and row.measurement_group != group:
                    raise ValueError(
                        f"This legacy reading belongs to {row.measurement_group}; move it to the matching axis."
                    )
                if (self.is_new() and self.amended_from and row.self_error_length in (None, "")
                        and row.self_error_um not in (None, "")):
                    row.self_error_length = legacy_self_error_in_length(row.self_error_um, unit_system)
                _position, average, deviation = reading_values(
                    row, calculation_method(result), unit_system, optional_series=True,
                    squareness_length_input=bool(self.squareness_length_input),
                )
            except ValueError as error:
                frappe.throw(_("Axis {0}, reading row {1}: {2}").format(self.study_caption(axis), row.idx, str(error)))
            deviations.append(deviation)
            row.average_mm = float(average) if average is not None else None
            row.deviation_um = float(deviation)
            row.deviation_length = float(deviation / UNITS[unit_system][2])
            # Legacy records use this field for archived PDFs; new readings do not.
            row.measurement_group = None
        return deviations

    def validate_workflow_action(self):
        previous = self.get_doc_before_save()
        state = self.workflow_state or DRAFT
        previous_state = (previous.workflow_state if previous else None) or DRAFT

        if self.docstatus == 1:
            if previous_state == PENDING and state == ISSUED:
                require_workflow_action(self.name, ISSUE, MANAGER)
                return
        elif previous_state == DRAFT:
            if state == DRAFT:
                require_role(ENGINEER)
                self.workflow_state = DRAFT
                return
            if previous and state == PENDING:
                require_workflow_action(self.name, SEND, ENGINEER)
                return
        elif previous_state == PENDING and state == DRAFT:
            require_workflow_action(self.name, RETURN, MANAGER)
            return

        frappe.throw(_("Use the permitted Calibration Certificate workflow actions."), frappe.PermissionError)

    def validate_sales_order(self):
        if not self.sales_order:
            return
        # Lock until the certificate is saved so a concurrent order cancellation
        # cannot leave a newly issued certificate attached to a cancelled order.
        order = frappe.get_doc("Sales Order", self.sales_order, for_update=True)
        order.check_permission("read")
        if order.docstatus != 1:
            frappe.throw(_("Select a submitted Sales Order."))
        if self.customer and self.customer != order.customer:
            frappe.throw(_("The Sales Order must belong to the selected customer."))
        if not order.company:
            frappe.throw(_("The Sales Order must have an issuing Company."))
        return order

    def apply_customer_instrument(self, previous):
        if self.is_new() and self.amended_from:
            original = frappe.db.get_value(self.doctype, self.amended_from, "customer_instrument")
            if original and self.customer_instrument and self.customer_instrument != original:
                frappe.throw(_("An amendment must stay linked to the original Customer Instrument."))
            self.customer_instrument = self.customer_instrument or original
        if not self.customer_instrument:
            if (self.is_new() and not self.amended_from) or (previous and previous.customer_instrument):
                frappe.throw(_("Select a registered Customer Instrument."))
            return

        instrument = frappe.get_doc("Calibration Instrument", self.customer_instrument, for_update=self.docstatus == 1)
        instrument.check_permission("read")
        if instrument.instrument_status == "Retired":
            frappe.throw(_("A retired Customer Instrument cannot be used for calibration."))
        if not instrument.oem_serial:
            frappe.throw(_("Enter the OEM Serial Number on the Customer Instrument before using it."))
        if previous and (
            previous.customer_instrument != instrument.name or previous.device_model != instrument.device_model
            or (previous.oem_serial or "") != (instrument.oem_serial or "")
        ):
            saved = {row.name for table in CERTIFICATE_READING_TABLES for row in previous.get(table)
                     if has_reference_or_measurement(row)}
            if any(row.name in saved for table in CERTIFICATE_READING_TABLES for row in self.get(table)):
                frappe.throw(_("Clear the previous readings before changing the Customer Instrument or its identity."))
        if not self.address or (
            previous and self.address == previous.address
            and (previous.customer_instrument != instrument.name or previous.customer != instrument.customer)
        ):
            self.address = instrument.customer_address
        self.customer = instrument.customer
        self.device_model = instrument.device_model
        self.device_type = instrument.device_type
        self.oem_serial = instrument.oem_serial
        self.asset_tag = instrument.asset_tag

    def set_device_defaults(self, previous):
        device = read_device_type(self.device_type)
        source = previous or (frappe.get_doc(self.doctype, self.amended_from) if self.amended_from else None)
        if source:
            if not previous:
                source.check_permission("read")
            if source.device_type != device.name:
                source = None
        old_axes = {row.axis_number or row.idx: row for row in source.results} if source else {}

        for field in ACCREDITATION_FIELDS:
            self.set(field, device.get(field))
        if self.docstatus == 1 and (self.ulr_number or self.ulr_valid_till):
            if not self.ulr_number or not self.ulr_valid_till:
                frappe.throw(_("Set both the Calibration ULR Number and its validity date on the Device Type."))
            if getdate(self.ulr_valid_till) < getdate(self.issue_date):
                frappe.throw(_("The Device Type's ULR is not valid on the certificate issue date."))

        references = {}
        approving = self.docstatus == 1 or self.workflow_state == PENDING
        for field, (link_field, snapshot_field) in AXIS_REFERENCE_FIELDS.items():
            doctype, title_field = CATALOGS[field]
            saved = next((row for row in old_axes.values() if row.get(link_field)), None)
            legacy_label = source.get(LEGACY_LABELS[field]) if source else None
            filters = {title_field: sanitize_html(legacy_label)} if legacy_label else None
            if filters and field == "calibration_procedure":
                filters["docstatus"] = ["!=", 2]
            legacy_name = frappe.db.get_value(doctype, filters) if filters else None
            if (
                field == "calibration_procedure" and saved
                and frappe.db.get_value(doctype, saved.get(link_field), "docstatus") == 2
                and not any(has_measured_series(row) for table in CERTIFICATE_READING_TABLES for row in self.get(table))
            ):
                # Permit updating the reference only after removing measurements
                # taken against the old revision. Never silently relabel readings.
                saved, legacy_name = None, None
            name = (saved.get(link_field) if saved else legacy_name) or device.get(field)
            if not name:
                frappe.throw(_("Set a {0} on the selected Device Type.").format(_(doctype)))
            reference = read_reference(field, name, require_submitted=approving,
                                       for_update=approving and field == "calibration_procedure")
            label = (saved.get(snapshot_field) if saved else legacy_label if legacy_name else None) or reference["label"]
            references.update({link_field: reference["name"], snapshot_field: label})

        pending = previous and previous.workflow_state == PENDING
        model_axes = {}
        legacy_axes = {}
        if not pending:
            model = frappe.get_doc("Calibration Device Model", self.device_model)
            model.check_permission("read")
            names = {spec.measurement_group_link for spec in model.axis_configurations if spec.measurement_group_link}
            group_labels = {
                item.name: item.group_name for item in frappe.get_all(
                    "Calibration Measurement Group", filters={"name": ["in", sorted(names)]}, fields=["name", "group_name"],
                )
            } if names else {}
            model_axes = {(spec.axis_no or spec.idx, spec.measurement_group_link): spec
                          for spec in model.axis_configurations}
            legacy_axes = {(axis, group_labels.get(link)): spec for (axis, link), spec in model_axes.items()}
        for index, row in enumerate(self.results, 1):
            row.update(references)
            unit = row.unit_system or METRIC
            axis = row.axis_number or index
            physical = physical_axis(axis)
            identifier = f"{physical} · {row.measurement_group}" if row.physical_axis_no else physical
            if unit not in UNITS:
                continue  # The axis validator reports unsupported units.
            if pending:
                old = old_axes.get(axis)
                row.uncertainty_um = old.uncertainty_um if old and (old.unit_system or METRIC) == unit else None
                if row.uncertainty_um in (None, ""):
                    frappe.throw(_("Axis {0} has no saved Expanded Uncertainty. Return the certificate to Draft.")
                                 .format(identifier))
                continue
            spec = (model_axes.get((physical, row.measurement_group_link)) if row.measurement_group_link else
                    legacy_axes.get((physical, row.measurement_group)))
            if not spec and source and source.device_model == self.device_model:
                # A Model can be manually remapped without rebinding the readings
                # or uncertainty of certificates saved before the change.
                old = old_axes.get(axis)
                if old and old.uncertainty_um not in (None, ""):
                    row.uncertainty_um = old.uncertainty_um
                    continue
            if not spec or spec.unit_system != unit or spec.expanded_uncertainty in (None, ""):
                frappe.throw(_("Set Expanded Uncertainty ({0}) for Axis {1} on Device Model {2} with the matching "
                               "unit system. Device Type uncertainty is not used.").format(
                                   UNITS[unit][1], identifier, self.device_model))
            row.uncertainty_um = spec.expanded_uncertainty

    def read_company_address(self, name):
        address = frappe.get_doc("Address", name, for_update=self.docstatus == 1)
        address.check_permission("read")
        if address.disabled or not any(
            link.link_doctype == "Company" and link.link_name == self.company for link in address.links
        ):
            frappe.throw(_("Select an active Company Address linked to the issuing Company."))
        return address

    def validate_calibrator(self):
        if not self.calibrated_by_user:
            frappe.throw(_("Select a Calibration Engineer in Calibrated By."))
        if self.calibrated_by_user == "Administrator":
            frappe.throw(_("Select the engineer's own User account in Calibrated By, not Administrator."))
        user = frappe.db.get_value(
            "User", self.calibrated_by_user, ["enabled", "user_type"], as_dict=True,
        )
        if not user or not user.enabled or user.user_type != "System User" or not frappe.db.exists(
            "Has Role", {"parenttype": "User", "parent": self.calibrated_by_user, "role": ENGINEER},
        ):
            frappe.throw(_("Calibrated By must be an enabled user with the Calibration Engineer role."))

    def set_brand_snapshot(self):
        if not self.brand:
            frappe.throw(_("Select a Brand in Make (Brand)."))
        brand = frappe.get_doc("Brand", self.brand)
        brand.check_permission("read")
        self.instrument_make = brand.brand

    def set_customer_snapshots(self):
        if not self.customer or not self.address:
            return  # The required Link fields are validated by Frappe.

        customer = frappe.get_doc("Customer", self.customer)
        customer.check_permission("read")
        address = frappe.get_doc("Address", self.address)
        address.check_permission("read")
        if address.disabled or not any(
            link.link_doctype == "Customer" and link.link_name == self.customer
            for link in address.links
        ):
            frappe.throw(_("Select an active address linked to the selected customer."))

        self.customer_name = customer.customer_name
        self.customer_address = compact_customer_address(address)

    def validate_sales_invoice(self):
        if not self.sales_invoice:
            return
        if not self.sales_order:
            frappe.throw(_("Link a Sales Order before linking a Sales Invoice."))
        invoice = frappe.get_doc("Sales Invoice", self.sales_invoice, for_update=True)
        invoice.check_permission("read")
        if invoice.docstatus != 1:
            frappe.throw(_("Select a submitted Sales Invoice."))
        if invoice.customer != self.customer or invoice.company != self.company:
            frappe.throw(_("The Sales Invoice must match the certificate's Customer and Company."))
        orders = {row.sales_order for row in invoice.items if row.sales_order}
        if orders != {self.sales_order}:
            frappe.throw(_(
                "The Sales Invoice must reference the certificate's Sales Order and no other Sales Order."
            ))

    def before_update_after_submit(self):
        previous = self.get_doc_before_save()
        self.validate_issued_fields(previous, ignored={"sales_invoice"})
        if (self.sales_invoice or None) != (previous.sales_invoice or None):
            require_role(MANAGER)
            order = self.validate_sales_order()
            if order and self.company != order.company:
                frappe.throw(_("The issued Company must match the Sales Order to change the invoice link."))
            self.validate_sales_invoice()

    def before_cancel(self):
        # Frappe skips its usual after-submit field validation on cancellation.
        # Desk may already have supplied a workflow state; only write our canonical one.
        self.validate_issued_fields(self.get_doc_before_save(), ignored={"workflow_state"})
        self.workflow_state = CANCELLED

    def on_trash(self):
        if self.docstatus != 0:
            frappe.throw(_("Keep issued and cancelled calibration certificates for traceability and QR verification."))

    def validate_issued_fields(self, previous, ignored):
        if business_values(self, ignored) != business_values(previous, ignored):
            frappe.throw(_("Issued certificate fields cannot be changed."), frappe.UpdateAfterSubmitError)
        for table in self.meta.get_table_fields():
            current_rows = [(row.name, business_values(row)) for row in self.get(table.fieldname)]
            old_rows = [(row.name, business_values(row)) for row in previous.get(table.fieldname)]
            if current_rows != old_rows:
                frappe.throw(_("Issued certificate rows cannot be changed."), frappe.UpdateAfterSubmitError)

    def validate_issuance_details(self):
        additional = self.additional_masters_by_axis()
        for row in self.results:
            label = self.study_caption(row.axis_number)
            if not row.calibration_master and not additional.get(row.axis_number):
                frappe.throw(_("Select a Calibration Master for Axis {0}.").format(label))
            if not group_readings(self, row.axis_number):
                frappe.throw(_("Enter at least one reading for Axis {0}.").format(label))
            if requires_mpe(row) and row.mpe_base_um in (None, ""):
                frappe.throw(_("Set the MPE Constant on the Model for Axis {0} ({1}).").format(
                    physical_axis(row.axis_number), row.measurement_group))

    def before_submit(self):
        self.validate_issuance_details()
        calibrator_name = (frappe.db.get_value("User", self.calibrated_by_user, "full_name") or "").strip()
        if not calibrator_name or calibrator_name.casefold() == "administrator":
            frappe.throw(_("Set the calibration engineer's actual full name on their User profile before issuing."))
        company = frappe.get_doc("Company", self.company)
        self.issuer_name = company.company_name
        address = self.company_address or get_default_address("Company", self.company)
        self.issuer_address = plain_address(self.read_company_address(address).as_dict()) if address else ""
        if not self.issuer_name or not self.issuer_address:
            frappe.throw(_("Set a legal name and an active address for the issuing Company before approval."))

        for row in self.results:
            row.procedure_revision_snapshot = row.calibration_procedure
        self.calibrated_by = calibrator_name
        self.authorized_user = frappe.session.user
        self.authorized_by = get_fullname(self.authorized_user)
        self.verification_token = token_urlsafe(24)
        self.certificate_number = self.name if self.series_document_id else self.next_certificate_series_number()
        if frappe.db.exists(self.doctype, {"certificate_number": self.certificate_number}):
            frappe.throw(_("This series would reuse a Certificate Number. Adjust its counter in Document Naming Settings."))
        branding = company_branding_snapshot(company)
        if not (branding.get("letter_head_text") or branding.get("letter_head_image_snapshot")):
            branding.update(letter_head_snapshot(self.letter_head))
        self.update(branding)
        self.branding_v2 = 1
        logo = read_device_type(self.device_type).nabl_logo
        if logo:
            if not self.cc_number:
                frappe.throw(_("Set the CC Number on the Device Type to issue a certificate with the NABL symbol."))
            self.nabl_logo_snapshot = image_snapshot(logo, _("NABL Accreditation Logo"))
        if self.customer_instrument:
            frappe.db.set_value("Calibration Instrument", self.customer_instrument,
                                {"baseline_locked": 1, "has_issued_certificate": 1},
                                update_modified=False)


def has_reference_or_measurement(row):
    return row.get("self_error_length") not in (None, "") or has_measured_series(row)


def has_measured_series(row):
    return any(row.get(field) not in (None, "") for field in ("series_1", "series_2", "series_3", "measured_value"))


def default_due_date(calibration_date):
    return add_days(add_years(getdate(calibration_date), 1), -1)


def map_legacy_axes(doc):
    """Split old grouped readings on a draft or amendment, without dropping incomplete data."""
    if (any(doc.get(table) for axis, table in READINGS_BY_AXIS.items() if axis > 1)
            or not 1 <= len(doc.results) <= 2 or any(row.axis_number for row in doc.results)):
        return False
    axes = {row.measurement_group: i for i, row in enumerate(doc.results, 1)}
    if len(axes) != len(doc.results) or not set(axes).issubset(GROUPS):
        return False
    if any(row.measurement_group not in axes for row in doc.readings):
        return False

    grouped = {axis: [] for axis in READINGS_BY_AXIS}
    for row in doc.readings:
        grouped[axes[row.measurement_group]].append(row)
        row.measurement_group = None
    for row in doc.results:
        row.axis_number = axes[row.measurement_group]
    for axis, table in READINGS_BY_AXIS.items():
        doc.set(table, grouped[axis])
        for index, row in enumerate(doc.get(table), 1):
            row.idx = index
    doc.measuring_axes = max(doc.measuring_axes or 1, len(doc.results))
    return True


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def calibration_engineer_query(doctype, txt, searchfield, start, page_len, filters):
    """Return only names needed by the certificate's User link, not the User directory."""
    frappe.has_permission(DOCTYPE, ptype="read", throw=True)
    user = frappe.qb.DocType("User")
    role = frappe.qb.DocType("Has Role")
    engineers = frappe.qb.from_(role).select(role.parent).where(
        (role.parenttype == "User") & (role.role == ENGINEER)
    )
    term = f"%{txt}%"
    return (
        frappe.qb.from_(user).select(user.name, user.full_name)
        .where(
            (user.enabled == 1) & (user.user_type == "System User") & (user.name != "Administrator")
            & user.name.isin(engineers)
            & (user.name.like(term) | user.full_name.like(term))
        )
        .orderby(user.full_name, user.name)
        .offset(max(0, start)).limit(min(100, max(1, page_len)))
        .run()
    )


def business_values(doc, ignored=()):
    return {
        key: value
        for key, value in doc.get_valid_dict(convert_dates_to_str=True, ignore_virtual=True).items()
        if key not in ignored and doc.meta.get_field(key)
    }


def plain_address(address):
    formatted = get_address_display(address) or ""
    with_line_breaks = re.sub(r"<br\b[^>]*>|</(?:div|p|li)\s*>", "\n", formatted, flags=re.I)
    plain_text = unescape(strip_html(with_line_breaks))
    return "\n".join(line.strip() for line in plain_text.splitlines() if line.strip())


def compact_customer_address(address):
    def field(name):
        return " ".join((address.get(name) or "").split())

    locality = " - ".join(filter(None, (field("city"), field("pincode"))))
    region = ", ".join(filter(None, (locality, field("county"), field("state"), field("country"))))
    return "\n".join(filter(None, (field("address_line1"), field("address_line2"), region)))
