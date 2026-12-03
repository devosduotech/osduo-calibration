import re
from collections import defaultdict
from html import unescape
from secrets import token_urlsafe

import frappe
from frappe import _
from frappe.contacts.doctype.address.address import get_address_display, get_default_address
from frappe.model.document import Document
from frappe.utils import get_fullname, getdate
from frappe.utils.data import strip_html

from osduo_calibration.calculations import (
    AXES, GROUPS, HEIGHT, SQUARENESS, decimal_value, mpe_values, reading_values, summary,
)
from osduo_calibration.workflow import (
    CANCELLED, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, SEND,
    require_role, require_workflow_action,
)


class CalibrationCertificate(Document):
    def validate(self):
        self.certificate_number = (self.certificate_number or "").strip() or None
        self.validate_workflow_action()
        self.validate_sales_order()
        self.set_customer_snapshots()
        self.validate_sales_invoice()
        if self.docstatus == 0:
            self.authorized_by = None
            self.authorized_user = None
            self.verification_token = None
            self.issuer_name = None
            self.issuer_address = None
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
        if self.docstatus == 0 and self.workflow_state == PENDING:
            self.validate_issuance_details()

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

        frappe.throw(_("Use the permitted Calibration Certificate workflow actions."), frappe.PermissionError)

    def validate_sales_order(self):
        if not self.sales_order:
            frappe.throw(_("A submitted Sales Order is required."))
        # Lock until the certificate is saved so a concurrent order cancellation
        # cannot leave a newly issued certificate attached to a cancelled order.
        order = frappe.get_doc("Sales Order", self.sales_order, for_update=True)
        order.check_permission("read")
        if order.docstatus != 1:
            frappe.throw(_("Select a submitted Sales Order."))
        if self.customer != order.customer:
            frappe.throw(_("The Sales Order must belong to the selected customer."))
        if not order.company or (self.company and self.company != order.company):
            frappe.throw(_("The issuing Company must match the Sales Order."))
        self.company = order.company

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
        self.customer_address = plain_address(address.as_dict())

    def validate_sales_invoice(self):
        if not self.sales_invoice:
            return
        invoice = frappe.get_doc("Sales Invoice", self.sales_invoice, for_update=True)
        invoice.check_permission("read")
        if invoice.docstatus != 1:
            frappe.throw(_("Select a submitted Sales Invoice."))
        if invoice.customer != self.customer or invoice.company != self.company:
            frappe.throw(_("The Sales Invoice must match the certificate's Customer and Company."))
        orders = {row.sales_order for row in invoice.items if row.sales_order}
        if not self.sales_order or orders != {self.sales_order}:
            frappe.throw(_(
                "The Sales Invoice must reference the certificate's Sales Order and no other Sales Order."
            ))

    def before_update_after_submit(self):
        previous = self.get_doc_before_save()
        self.validate_issued_fields(previous, ignored={"sales_invoice"})
        if (self.sales_invoice or None) != (previous.sales_invoice or None):
            require_role(MANAGER)
            self.validate_sales_order()
            self.validate_sales_invoice()

    def before_cancel(self):
        # Frappe skips its usual after-submit field validation on cancellation.
        # Desk may already have supplied a workflow state; only write our canonical one.
        self.validate_issued_fields(self.get_doc_before_save(), ignored={"workflow_state"})
        self.workflow_state = CANCELLED

    def validate_issued_fields(self, previous, ignored):
        if business_values(self, ignored) != business_values(previous, ignored):
            frappe.throw(_("Issued certificate fields cannot be changed."), frappe.UpdateAfterSubmitError)
        for table in self.meta.get_table_fields():
            current_rows = [(row.name, business_values(row)) for row in self.get(table.fieldname)]
            old_rows = [(row.name, business_values(row)) for row in previous.get(table.fieldname)]
            if current_rows != old_rows:
                frappe.throw(_("Issued certificate rows cannot be changed."), frappe.UpdateAfterSubmitError)

    def validate_issuance_details(self):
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

    def before_submit(self):
        self.validate_issuance_details()
        self.issuer_name = frappe.get_doc("Company", self.company).company_name
        address = get_default_address("Company", self.company)
        self.issuer_address = plain_address(frappe.get_doc("Address", address).as_dict()) if address else ""
        if not self.issuer_name or not self.issuer_address:
            frappe.throw(_("Set a legal name and an active address for the issuing Company before approval."))

        self.authorized_user = frappe.session.user
        self.authorized_by = get_fullname(self.authorized_user)
        self.verification_token = token_urlsafe(24)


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
