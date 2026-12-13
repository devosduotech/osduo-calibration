import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate

from osduo_calibration.device_catalog import read_certificate_model
from osduo_calibration.instrument_renewals import effective_calibration

DOCTYPE = "Calibration Instrument"
BASELINE_FIELDS = ("initial_certificate_no", "initial_calibration_date", "initial_due_date", "initial_lab")


class CalibrationInstrument(Document):
    @property
    def device_type_title(self):
        device_type = self.get("device_type")
        return frappe.db.get_value("Calibration Device Type", device_type, "device_type") if device_type else None

    def validate(self):
        previous = self.get_doc_before_save()
        self.has_issued_certificate = int(bool(previous and previous.has_issued_certificate))
        already_locked = bool(previous and (previous.baseline_locked or previous.has_issued_certificate))
        if already_locked and any(
            str(self.get(field) or "") != str(previous.get(field) or "") for field in BASELINE_FIELDS
        ):
            frappe.throw(_("Initial calibration details are locked and cannot be edited."))
        self.baseline_locked = int(already_locked or bool(cint(self.baseline_locked)))

        if self.initial_calibration_date:
            calibration_date = getdate(self.initial_calibration_date)
            if calibration_date > getdate():
                frappe.throw(_("Initial Last Calibration Date cannot be in the future."))
            if self.initial_due_date and getdate(self.initial_due_date) <= calibration_date:
                frappe.throw(_("Initial Next Due On must be after Last Calibration Date."))

        if not self.customer or not self.device_model:
            frappe.throw(_("Select a Customer and Model for the instrument."))
        customer = frappe.get_doc("Customer", self.customer)
        customer.check_permission("read")
        if self.customer_address:
            address = frappe.get_doc("Address", self.customer_address)
            address.check_permission("read")
            if address.disabled or not any(
                link.link_doctype == "Customer" and link.link_name == self.customer for link in address.links
            ):
                frappe.throw(_("Select an active site address linked to the instrument's Customer."))

        model = frappe.get_doc("Calibration Device Model", self.device_model)
        model.check_permission("read")
        self.oem_serial = (self.oem_serial or "").strip() or None
        if not self.oem_serial:
            frappe.throw(_("Enter an OEM Serial Number for the instrument."))
        self.update(instrument_display_values(model, self.oem_serial))
        self.serial_key = self.oem_serial.casefold()
        existing = frappe.db.exists(DOCTYPE, {
            "device_model": self.device_model, "serial_key": self.serial_key, "name": ["!=", self.name],
        })
        if existing:
            frappe.throw(_("An instrument already uses this Model and OEM Serial Number."))


def instrument_display_values(model, serial):
    title = f"{model.model[:68]} · {serial[:68]}" if serial else model.model
    return {"instrument_title": title, "model_number": model.model, "device_type": model.device_type}


def on_doctype_update():
    # Enforce the same rule for concurrent inserts. Missing serials are NULL.
    frappe.db.add_unique(DOCTYPE, ["device_model", "serial_key"], "calibration_instrument_model_serial")


@frappe.whitelist()
def certificate_defaults(instrument: str):
    doc = frappe.get_doc(DOCTYPE, instrument)
    doc.check_permission("read")
    if doc.instrument_status == "Retired":
        frappe.throw(_("A retired Customer Instrument cannot be used for calibration."))
    if not doc.oem_serial:
        frappe.throw(_("Enter the OEM Serial Number on the Customer Instrument before using it."))
    # Check compatibility before Desk replaces the customer, site, or Model.
    read_certificate_model(doc.device_model)
    return {field: doc.get(field) for field in ("customer", "customer_address", "device_type", "device_model",
                                               "oem_serial", "asset_tag")}


@frappe.whitelist()
def calibration_history(instrument: str):
    doc = frappe.get_doc(DOCTYPE, instrument)
    doc.check_permission("read")
    certificate = "Calibration Certificate"
    filters = {"customer_instrument": instrument, "docstatus": ["in", [1, 2]]}
    history = frappe.get_list(
        certificate, filters=filters,
        fields=["name", "certificate_number", "customer_name", "calibration_date", "issue_date", "due_date",
                "workflow_state", "amended_from", "docstatus", "creation"],
        order_by="calibration_date desc, issue_date desc, creation desc, name desc", limit_page_length=0,
    ) if frappe.has_permission(certificate, "read") else []
    return {"records": history, "summary": effective_calibration(
        doc, history, complete=len(history) == frappe.db.count(certificate, filters),
    )}
