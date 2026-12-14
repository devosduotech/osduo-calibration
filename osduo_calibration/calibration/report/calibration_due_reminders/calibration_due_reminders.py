from collections import defaultdict

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import getdate

from osduo_calibration.instrument_renewals import effective_calibration

CERTIFICATE = "Calibration Certificate"
INSTRUMENT = "Calibration Instrument"
OVERDUE, DUE_SOON, DUE_LATER = "Overdue", "Due in 0–7 Days", "Due in 8–30 Days"
REVIEW, UNSCHEDULED = "Needs Review", "Unscheduled"
BUCKETS = (OVERDUE, DUE_SOON, DUE_LATER, REVIEW, UNSCHEDULED)


def execute(filters=None):
    filters = frappe._dict(filters or {})
    query = {"instrument_status": ["!=", "Retired"]}
    if filters.instrument_status in ("Active", "Out for Calibration"):
        query["instrument_status"] = filters.instrument_status
    if filters.customer:
        query["customer"] = filters.customer
    instruments = frappe.get_list(
        INSTRUMENT, filters=query, limit_page_length=0,
        fields=["name", "customer", "customer_address", "device_model", "oem_serial", "asset_tag",
                "instrument_status", "initial_due_date", "initial_calibration_date", "has_issued_certificate"],
    )
    names = [instrument.name for instrument in instruments]
    counts = {}
    histories = defaultdict(list)
    certificate = frappe.qb.DocType(CERTIFICATE)
    for offset in range(0, len(names), 500):
        batch = names[offset:offset + 500]
        scope = {"customer_instrument": ["in", batch], "docstatus": ["in", [1, 2]]}
        # Counts are only used to suppress dates based on incomplete history.
        # Certificate fields below are subject to the requesting user's permissions.
        counts.update(
            frappe.qb.from_(certificate)
            .select(certificate.customer_instrument, Count(certificate.name))
            .where(certificate.customer_instrument.isin(batch) & certificate.docstatus.isin([1, 2]))
            .groupby(certificate.customer_instrument)
            .run()
        )
        if frappe.has_permission(CERTIFICATE, "read"):
            for row in frappe.get_list(
                CERTIFICATE, filters=scope, limit_page_length=0,
                fields=["name", "customer_instrument", "certificate_number", "calibration_date", "issue_date",
                        "creation", "due_date", "docstatus", "amended_from"],
            ):
                histories[row.customer_instrument].append(row)

    today = getdate()
    data = []
    for instrument in instruments:
        history = histories[instrument.name]
        complete = len(history) == counts.get(instrument.name, 0)
        reminder = reminder_row(instrument, history, today, complete=complete)
        if reminder and (not filters.bucket or reminder["bucket"] == filters.bucket):
            data.append(reminder)
    data.sort(key=lambda row: (BUCKETS.index(row["bucket"]), row["days_left"] or 0, row["instrument"]))
    return get_columns(), data


def reminder_row(instrument, history, today, *, complete=True):
    summary = effective_calibration(instrument, history, complete=complete)
    days = (getdate(summary["due_date"]) - today).days if summary["due_date"] else None
    if summary["needs_review"]:
        bucket = REVIEW
    elif days is None:
        bucket = UNSCHEDULED
    elif days < 0:
        bucket = OVERDUE
    elif days <= 7:
        bucket = DUE_SOON
    elif days <= 30:
        bucket = DUE_LATER
    else:
        return None
    return {
        "instrument": instrument.name, "customer": instrument.customer, "customer_address": instrument.customer_address,
        "device_model": instrument.device_model, "oem_serial": instrument.oem_serial, "asset_tag": instrument.asset_tag,
        "instrument_status": instrument.instrument_status, "days_left": days, "bucket": bucket,
        **{field: summary[field] for field in ("certificate", "calibration_date", "due_date", "source")},
    }


def get_columns():
    fields = (
        ("instrument", _("Instrument"), 142, INSTRUMENT), ("customer", _("Customer"), 165, "Customer"),
        ("customer_address", _("Site"), 120, "Address"), ("device_model", _("Model"), 122, "Calibration Device Model"),
        ("oem_serial", _("OEM Serial No."), 110, None), ("asset_tag", _("Asset Tag / ID"), 112, None),
        ("instrument_status", _("Instrument Status"), 130, None),
        ("certificate", _("Latest Certificate"), 145, CERTIFICATE),
        ("calibration_date", _("Last Calibration"), 116, "Date"), ("due_date", _("Next Due On"), 116, "Date"),
        ("days_left", _("Days Remaining"), 105, "Int"), ("bucket", _("Reminder Bucket"), 120, None),
        ("source", _("Due Date Source"), 145, None),
    )
    return [
        {"fieldname": field, "label": label, "width": width,
         "fieldtype": "Date" if option == "Date" else "Int" if option == "Int" else "Link" if option else "Data",
         **({"options": option} if option not in (None, "Date", "Int") else {})}
        for field, label, width, option in fields
    ]
