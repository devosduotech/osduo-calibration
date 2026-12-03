import re
from collections import defaultdict
from html import unescape
from secrets import token_urlsafe

import frappe
from frappe import _
from frappe.contacts.doctype.address.address import get_address_display
from frappe.model.document import Document
from frappe.utils import get_fullname, getdate
from frappe.utils.data import strip_html

from osduo_calibration.calculations import (
    AXES, GROUPS, HEIGHT, SQUARENESS, decimal_value, mpe_values, reading_values, summary,
)


class CalibrationCertificate(Document):
    def validate(self):
        self.certificate_number = (self.certificate_number or "").strip() or None
        self.set_customer_snapshots()
        self.validate_sales_customer("Sales Order", self.sales_order)
        self.validate_sales_customer("Sales Invoice", self.sales_invoice)
        if self.docstatus == 0:
            self.authorized_by = None
            self.authorized_user = None
            self.verification_token = None
        if self.calibration_date and self.issue_date and getdate(self.issue_date) < getdate(self.calibration_date):
            frappe.throw(_("Issue date must be on or after the calibration date."))
        if self.calibration_date and self.due_date and getdate(self.due_date) <= getdate(self.calibration_date):
            frappe.throw(_("The next due date must be after the calibration date."))
        if self.measuring_axes not in (1, 2):
            frappe.throw(_("Enter one or two measuring axes."))

        deviations = defaultdict(list)
        positions = defaultdict(set)
        for row in self.readings:
            if row.measurement_group not in GROUPS:
                frappe.throw(_("Select a valid measurement group on reading row {0}.").format(row.idx))
            try:
                position, average, deviation = reading_values(row)
                if position in positions[row.measurement_group]:
                    raise ValueError("Nominal positions must be unique within each group.")
            except ValueError as error:
                frappe.throw(_("Reading row {0}: {1}").format(row.idx, str(error)))
            positions[row.measurement_group].add(position)
            deviations[row.measurement_group].append(deviation)
            row.average_mm = float(average) if average is not None else None
            row.deviation_um = float(deviation)

        seen = set()
        for row in self.results:
            group = row.measurement_group
            try:
                if group in seen or group not in GROUPS:
                    raise ValueError("Choose a valid measurement group once.")
                if decimal_value(row.uncertainty_um, "Expanded uncertainty") <= 0:
                    raise ValueError("Expanded uncertainty must be greater than zero.")
                if decimal_value(row.coverage_factor, "Coverage factor") <= 0:
                    raise ValueError("Coverage factor must be greater than zero.")
                if not 0 < decimal_value(row.confidence_percent, "Confidence") <= 100:
                    raise ValueError("Confidence must be greater than 0 and at most 100 percent.")
                mpe_values(row)
            except ValueError as error:
                frappe.throw(_("Result row {0}: {1}").format(row.idx, str(error)))
            seen.add(group)
            row.minimum_um, row.maximum_um, row.span_um = (
                tuple(map(float, summary(deviations[group])))
                if deviations[group] else (None, None, None)
            )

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
        formatted = get_address_display(address.as_dict()) or ""
        with_line_breaks = re.sub(r"<br\b[^>]*>|</(?:div|p|li)\s*>", "\n", formatted, flags=re.I)
        plain_text = unescape(strip_html(with_line_breaks))
        self.customer_address = "\n".join(line.strip() for line in plain_text.splitlines() if line.strip())

    def validate_sales_customer(self, doctype, name):
        if not name:
            return
        sales_document = frappe.get_doc(doctype, name)
        sales_document.check_permission("read")
        if sales_document.customer != self.customer:
            frappe.throw(_("{0} must belong to the selected customer.").format(_(doctype)))

    def before_update_after_submit(self):
        previous = self.get_doc_before_save()
        if (self.sales_invoice or None) != (previous.sales_invoice or None):
            frappe.only_for("Calibration Approver")
            self.validate_sales_customer("Sales Invoice", self.sales_invoice)

    def before_submit(self):
        if not self.certificate_number:
            frappe.throw(_("Enter a unique Certificate Number before submitting."))

        groups = {row.measurement_group for row in self.readings}
        results = {row.measurement_group for row in self.results}
        allowed = ({HEIGHT}, {HEIGHT, SQUARENESS}) if self.measuring_axes == 1 else (set(AXES),)
        if groups != results or groups not in allowed:
            frappe.throw(_(
                "Enter matching readings and results for Height with optional Frontal Squareness, "
                "or for both X Axis and Z Axis on a two-axis instrument."
            ))
        for row in self.results:
            if row.measurement_group in (HEIGHT, SQUARENESS) and row.mpe_base_um in (None, ""):
                frappe.throw(_("Enter the MPE constant for {0}.").format(row.measurement_group))
        for row in self.traceability:
            if getdate(row.valid_until) < getdate(self.calibration_date):
                frappe.throw(_("Reference standard in row {0} expired before calibration.").format(row.idx))

        self.authorized_user = frappe.session.user
        self.authorized_by = get_fullname(self.authorized_user)
        self.verification_token = token_urlsafe(24)
