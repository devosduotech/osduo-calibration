import json
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.handler import execute_cmd
from frappe.utils import add_days, getdate, nowdate
from pypdf import PdfReader

from erpnext.accounts.utils import get_fiscal_years
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

from osduo_calibration.api import download_pdf
from osduo_calibration.install import ULR_FIELD, ULR_VALID_TILL_FIELD
from osduo_calibration.pdf import certificate_pdf, sticker_pdf
from osduo_calibration.workflow import (
    CANCELLED, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, SEND,
)
from osduo_calibration.www.calibration_verification import get_context

try:
    from frappe.tests import IntegrationTestCase
except ImportError:  # Frappe v15
    from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

# The suite builds its own sales/accounting fixtures. Avoid loading unrelated
# ERPNext test datasets on a restored site.
IGNORE_TEST_RECORD_DEPENDENCIES = ["Workflow State", "Sales Order", "Company", "Customer", "Address",
                                   "Sales Invoice", "User"]


class TestCalibrationCertificate(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        code = frappe.generate_hash(length=6).upper()
        cls.company = cls.make_company(f"OSDuo Issuer {code}", code)
        cls.other_company = cls.make_company(f"OSDuo Other Issuer {code}", "O" + code)
        if not get_fiscal_years(nowdate(), company=cls.company, boolean=True):
            year = getdate().year
            frappe.get_doc(
                doctype="Fiscal Year", year=f"OSDuo FY {year} {code}",
                year_start_date=f"{year}-01-01", year_end_date=f"{year}-12-31",
                companies=[{"company": cls.company}],
            ).insert()
        cls.customer = cls.make_customer(f"OSDuo Customer {code}")
        cls.other_customer = cls.make_customer(f"OSDuo Other Customer {code}")
        cls.address = cls.make_address(cls.customer, "Customer", "Customer Address at Issue")
        cls.issuer_address = cls.make_address(cls.company, "Company", "Issuer Address at Issue")
        cls.item = frappe.get_doc(
            doctype="Item", item_code=f"CAL-{code}", item_group="Services", is_stock_item=0,
            stock_uom="Nos",
        ).insert().name
        cls.price_list = frappe.get_doc(
            doctype="Price List", price_list_name=f"OSDuo Selling {code}", selling=1, currency="INR",
        ).insert().name
        cls.engineer = cls.make_user(f"cal-engineer-{code}@example.test", ENGINEER, "Sales User", "Accounts User")
        cls.manager = cls.make_user(f"cal-manager-{code}@example.test", MANAGER, "Sales User", "Accounts User")
        cls.sales_user = cls.make_user(f"cal-sales-{code}@example.test", "Sales Manager")

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, "Administrator")
        self.order = self.make_order()

    @staticmethod
    def make_company(name, abbreviation):
        return frappe.get_doc(
            doctype="Company", company_name=name, abbr=abbreviation, country="India",
            default_currency="INR", create_chart_of_accounts_based_on="Standard Template",
            chart_of_accounts="Standard",
        ).insert().name

    @staticmethod
    def make_user(email, *roles):
        return frappe.get_doc(
            doctype="User", email=email.lower(), first_name=email.split("@")[0], send_welcome_email=0,
            roles=[{"role": role} for role in roles], user_type="System User",
        ).insert().name

    @staticmethod
    def make_customer(name):
        return frappe.get_doc(
            doctype="Customer", customer_name=name, customer_type="Company",
            customer_group="Individual", territory="India",
        ).insert().name

    @staticmethod
    def make_address(name, doctype, title):
        return frappe.get_doc(
            doctype="Address", address_title=title, address_type="Billing",
            address_line1=title, city="Pune", country="India", is_primary_address=1,
            links=[{"link_doctype": doctype, "link_name": name}],
        ).insert().name

    def make_order(self, submit=True, customer=None, **values):
        order = frappe.get_doc(
            doctype="Sales Order", customer=customer or self.customer, company=self.company,
            delivery_date=add_days(nowdate(), 7), currency="INR", conversion_rate=1,
            selling_price_list=self.price_list, price_list_currency="INR", plc_conversion_rate=1,
            items=[{"item_code": self.item, "qty": 1, "rate": 100}],
            **values,
        ).insert()
        return order.submit() if submit else order

    def make_certificate(self, **overrides):
        values = dict(
            doctype="Calibration Certificate", sales_order=self.order.name, customer=self.customer,
            address=self.address, certificate_number="CAL-" + frappe.generate_hash(length=10),
            calibration_date=nowdate(), issue_date=nowdate(), due_date=add_days(nowdate(), 30),
            instrument_make="Example", instrument_model="HG", oem_serial="001", measuring_range="10 mm",
            least_count="0.001 mm", calibration_location="Lab", receipt_condition="Good",
            procedure_reference="LAB-01", reference_method="Comparison", temperature="20",
            relative_humidity="40", calibrated_by_user=self.engineer,
            traceability=[dict(standard_name="Gauge block", standard_serial="STD-001",
                               reference_certificate="STD-CAL", provider="Lab", valid_until=add_days(nowdate(), 60))],
            results=[dict(measurement_group="Height", mpe_base_um="2", uncertainty_um="1",
                          coverage_factor="2", confidence_percent="95")],
            readings=[dict(measurement_group="Height", nominal_mm="10", self_error_um="0",
                           series_1="10.001", series_2="10.001", series_3="10.001")],
        )
        return frappe.get_doc({**values, **overrides})

    def action(self, doc, action, user):
        frappe.set_user(user)
        frappe.local.form_dict = frappe._dict(doc=doc.as_json(), action=action)
        # Exercise the same override resolution and authorization as the Desk API.
        with patch.object(frappe.handler, "is_valid_http_method", return_value=None):
            execute_cmd("frappe.model.workflow.apply_workflow")
        return doc.reload()

    def issue(self, **overrides):
        frappe.set_user(self.engineer)
        doc = self.make_certificate(**overrides).insert()
        self.action(doc, SEND, self.engineer)
        return self.action(doc, ISSUE, self.manager)

    def test_desk_workspace_and_full_width_child_tables(self):
        workspace = frappe.get_doc("Workspace", "Calibration")
        self.assertTrue(workspace.public)
        self.assertIn(ENGINEER, {row.role for row in workspace.roles})
        self.assertIn(MANAGER, {row.role for row in workspace.roles})
        support_sequence = frappe.db.get_value("Workspace", "Support", "sequence_id")
        if support_sequence is not None:
            self.assertLess(workspace.sequence_id, support_sequence)
        shortcuts = {row.label: row for row in workspace.shortcuts}
        blocks = json.loads(workspace.content)
        self.assertEqual(set(shortcuts), {
            block["data"]["shortcut_name"] for block in blocks if block["type"] == "shortcut"
        })
        self.assertEqual(shortcuts["Calibration Certificate"].link_to, "Calibration Certificate")
        for label, field, value in (
            ("Pending Approval", "workflow_state", PENDING),
            ("Issued Certificates", "docstatus", 1),
        ):
            self.assertEqual(json.loads(shortcuts[label].stats_filter), [
                ["Calibration Certificate", field, "=", value],
            ])

        meta = frappe.get_meta("Calibration Certificate")
        columns = 1
        tables = set()
        for field in meta.fields:
            if field.fieldtype == "Section Break":
                columns = 1
            elif field.fieldtype == "Column Break":
                columns += 1
            elif field.fieldtype == "Table":
                self.assertEqual(columns, 1, field.fieldname)
                tables.add(field.fieldname)
        self.assertEqual(tables, {"readings", "results", "traceability"})

    def verify(self, token):
        frappe.local.form_dict = frappe._dict(token=token)
        context = frappe._dict()
        get_context(context)
        return context

    def test_optional_order_must_be_submitted_and_match(self):
        draft = self.make_order(submit=False)
        wrong = self.make_order(customer=self.other_customer)
        cancelled = self.make_order().cancel()
        frappe.set_user(self.engineer)
        for values, message in (
            ({"sales_order": draft.name}, "submitted Sales Order"),
            ({"sales_order": wrong.name}, "selected customer"),
            ({"company": self.other_company}, "issuing Company"),
            ({"sales_order": cancelled.name}, "cancelled document"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(frappe.ValidationError, message):
                self.make_certificate(**values).insert()
        doc = self.make_certificate().insert()
        self.assertEqual(doc.company, self.company)

    def test_order_supplies_customer_address_company_and_po(self):
        order = self.make_order(customer_address=self.address, po_no="CUSTOMER-PO-42")
        frappe.set_user(self.engineer)
        doc = self.make_certificate(
            sales_order=order.name, customer=None, address=None, customer_reference="wrong",
        ).insert()
        self.assertEqual((doc.customer, doc.address, doc.company, doc.customer_reference),
                         (self.customer, self.address, self.company, "CUSTOMER-PO-42"))

    def test_certificate_without_order_and_manual_customer_address(self):
        frappe.set_user("Administrator")
        wrong_address = self.make_address(self.other_customer, "Customer", "Unrelated Address")
        invoice = make_sales_invoice(self.order.name).insert().submit()
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "issuing Company"):
            self.make_certificate(sales_order=None).insert()
        with self.assertRaisesRegex(frappe.ValidationError, "active address linked"):
            self.make_certificate(sales_order=None, company=self.company, address=wrong_address).insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Link a Sales Order before"):
            self.make_certificate(sales_order=None, company=self.company, sales_invoice=invoice.name).insert()
        doc = self.issue(sales_order=None, company=self.company, customer_reference="MANUAL-PO")
        self.assertFalse(doc.sales_order)
        self.assertEqual((doc.customer_reference, doc.company), ("MANUAL-PO", self.company))

    def test_calibrator_link_and_issued_name(self):
        from frappe.desk.search import search_widget
        from frappe.utils import get_fullname

        frappe.set_user(self.engineer)
        query = (
            "osduo_calibration.calibration.doctype.calibration_certificate."
            "calibration_certificate.calibration_engineer_query"
        )
        self.assertEqual(search_widget("User", self.engineer, query=query)[0][0], self.engineer)
        self.assertFalse(search_widget("User", self.manager, query=query))
        with self.assertRaisesRegex(frappe.ValidationError, "enabled user with the Calibration Engineer"):
            self.make_certificate(calibrated_by_user=self.manager).insert()
        doc = self.issue()
        self.assertEqual(doc.calibrated_by, get_fullname(self.engineer))

    def test_company_ulr_validity_and_issued_snapshot(self):
        frappe.db.savepoint("test_company_ulr")
        try:
            frappe.db.set_value("Company", self.company, {
                ULR_FIELD: "ULR-42", ULR_VALID_TILL_FIELD: add_days(nowdate(), -1),
            })
            frappe.set_user(self.engineer)
            doc = self.make_certificate(ulr_number="manual").insert()
            self.assertEqual(doc.ulr_number, "ULR-42")
            self.action(doc, SEND, self.engineer)
            with self.assertRaisesRegex(frappe.ValidationError, "not valid on the certificate issue date"):
                self.action(doc, ISSUE, self.manager)
            frappe.db.set_value("Company", self.company, ULR_VALID_TILL_FIELD, nowdate())
            self.action(doc.reload(), ISSUE, self.manager)
            frappe.db.set_value("Company", self.company, ULR_FIELD, "NEW-ULR")
            self.assertEqual(doc.reload().ulr_number, "ULR-42")
        finally:
            frappe.db.rollback(save_point="test_company_ulr")

    def test_upgrade_returns_only_pending_without_calibrator_to_draft(self):
        from osduo_calibration.patches.return_pending_without_calibrator import execute

        frappe.set_user(self.engineer)
        legacy = self.make_certificate().insert()
        valid = self.make_certificate().insert()
        self.action(legacy, SEND, self.engineer)
        self.action(valid, SEND, self.engineer)
        issued = self.issue()
        token = issued.verification_token
        frappe.set_user("Administrator")
        for doc in (legacy, issued):
            frappe.db.set_value(doc.doctype, doc.name, "calibrated_by_user", None)
        execute()
        self.assertEqual(legacy.reload().workflow_state, DRAFT)
        self.assertFalse(frappe.db.exists(
            "Workflow Action", {"reference_doctype": legacy.doctype, "reference_name": legacy.name,
                                "workflow_state": PENDING, "status": "Open"},
        ))
        self.assertEqual(valid.reload().workflow_state, PENDING)
        self.assertEqual((issued.reload().workflow_state, issued.verification_token), (ISSUED, token))
        frappe.set_user(self.engineer)
        legacy.calibrated_by_user = self.engineer
        legacy.save()
        self.action(legacy, SEND, self.engineer)
        self.action(legacy, ISSUE, self.manager)
        self.assertEqual(legacy.docstatus, 1)

    def test_workflow_permissions_and_issuance(self):
        frappe.set_user(self.engineer)
        doc = self.make_certificate().insert()
        self.assertEqual(doc.workflow_state, DRAFT)
        with self.assertRaises(frappe.PermissionError):
            doc.submit()
        doc.reload().workflow_state = PENDING
        with self.assertRaises(frappe.PermissionError):
            doc.save()
        with self.assertRaises(frappe.ValidationError):
            self.action(doc.reload(), ISSUE, self.manager)
        with self.assertRaises(frappe.PermissionError):
            doc.reload().submit()
        self.action(doc.reload(), SEND, self.engineer)
        self.assertEqual((doc.docstatus, doc.workflow_state, doc.verification_token), (0, PENDING, None))
        with self.assertRaises(frappe.ValidationError):
            self.action(doc, ISSUE, self.engineer)
        frappe.set_user(self.manager)
        doc.reload().workflow_state = ISSUED
        with self.assertRaises(frappe.PermissionError):
            doc.submit()
        self.action(doc.reload(), ISSUE, self.manager)
        self.assertEqual((doc.docstatus, doc.workflow_state, doc.authorized_user), (1, ISSUED, self.manager))
        self.assertEqual(doc.readings[0].deviation_um, 1)
        self.assertEqual(doc.issuer_name, self.company)

    def test_approval_requires_number_and_valid_results(self):
        frappe.set_user(self.engineer)
        doc = self.make_certificate(certificate_number=None).insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Certificate Number"):
            self.action(doc, SEND, self.engineer)
        doc.reload()
        doc.certificate_number = "CAL-" + frappe.generate_hash(length=10)
        doc.results[0].measurement_group = "Z Axis"
        doc.save()
        with self.assertRaisesRegex(frappe.ValidationError, "matching readings and results"):
            self.action(doc, SEND, self.engineer)

    def test_optional_invoice_validation_and_frozen_fields(self):
        doc = self.issue()
        self.assertFalse(doc.sales_invoice)
        frappe.set_user("Administrator")
        draft = make_sales_invoice(self.order.name).insert()
        other = self.make_order()
        other_invoice = make_sales_invoice(other.name).insert().submit()
        unrelated_customer_order = self.make_order(customer=self.other_customer)
        unrelated_customer_invoice = make_sales_invoice(unrelated_customer_order.name).insert().submit()
        frappe.set_user(self.manager)
        for invoice, message in (
            (draft, "submitted Sales Invoice"),
            (other_invoice, "no other Sales Order"),
            (unrelated_customer_invoice, "match the certificate's Customer and Company"),
        ):
            doc.reload().sales_invoice = invoice.name
            with self.assertRaisesRegex(frappe.ValidationError, message):
                doc.save()
        frappe.set_user("Administrator")
        draft.submit()
        frappe.set_user(self.engineer)
        doc.reload().sales_invoice = draft.name
        with self.assertRaises(frappe.PermissionError):
            doc.save()
        frappe.set_user(self.manager)
        doc.reload().sales_invoice = draft.name
        doc.save()
        self.assertEqual(doc.reload().sales_invoice, draft.name)
        doc.issuer_name = "Tampered"
        with self.assertRaises(frappe.UpdateAfterSubmitError):
            doc.save()
        doc.reload().readings[0].series_1 = "10.010"
        with self.assertRaises(frappe.UpdateAfterSubmitError):
            doc.save()
        doc.reload().sales_invoice = None
        doc.save()
        self.assertFalse(doc.reload().sales_invoice)

    def test_invoice_items_must_match_the_order(self):
        frappe.set_user("Administrator")
        other_order = self.make_order()
        invoice = make_sales_invoice(self.order.name)
        other_invoice = make_sales_invoice(other_order.name)
        line = other_invoice.items[0].as_dict()
        line.update(name=None, idx=None)
        invoice.append("items", line)
        invoice.insert().submit()
        doc = self.issue()
        doc.sales_invoice = invoice.name
        with self.assertRaisesRegex(frappe.ValidationError, "no other Sales Order"):
            doc.save()

    def test_cancel_order_and_amend_against_replacement(self):
        doc = self.issue()
        second = self.issue()
        token = doc.verification_token
        frappe.set_user(self.sales_user)
        self.assertFalse(frappe.has_permission(doc.doctype, "cancel", doc=doc))
        self.order.reload().cancel()
        self.assertEqual((doc.reload().workflow_state, second.reload().docstatus), (CANCELLED, 2))
        self.assertEqual(self.verify(token).status, "Cancelled")
        self.assertEqual(doc.verification_token, token)

        frappe.set_user("Administrator")
        new_order = self.make_order()
        frappe.set_user(self.engineer)
        amended = self.make_certificate(sales_order=new_order.name, amended_from=doc.name).insert()
        self.assertEqual(amended.workflow_state, DRAFT)
        self.assertFalse(amended.verification_token)
        self.action(amended, SEND, self.engineer)
        self.action(amended, ISSUE, self.manager)
        self.assertNotEqual(amended.verification_token, token)
        self.assertEqual(self.verify(token).status, "Cancelled")
        self.assertEqual(self.verify(amended.verification_token).status, "Issued")
        amended.workflow_state = CANCELLED  # The Desk cancel RPC can set this before calling cancel().
        amended.cancel()
        self.assertEqual(self.verify(amended.verification_token).status, "Cancelled")

    def test_invoice_cancellation_is_transactional(self):
        invoice = make_sales_invoice(self.order.name).insert().submit()
        first = self.issue(sales_invoice=invoice.name)
        second = self.issue(sales_invoice=invoice.name)
        original = type(first).before_cancel
        reject = max(first.name, second.name)

        def fail_second(doc):
            if doc.name == reject:
                frappe.throw("Simulated certificate cancellation failure")
            original(doc)

        frappe.set_user("Administrator")
        frappe.db.savepoint("osduo_cancel_invoice")
        with patch.object(type(first), "before_cancel", fail_second):
            with self.assertRaisesRegex(frappe.ValidationError, "Simulated certificate cancellation failure"):
                invoice.reload().cancel()
        # Equivalent to request rollback after the propagated exception.
        frappe.db.rollback(save_point="osduo_cancel_invoice")
        self.assertEqual([doc.reload().docstatus for doc in (invoice, first, second)], [1, 1, 1])
        invoice.cancel()
        self.assertEqual([doc.reload().docstatus for doc in (invoice, first, second)], [2, 2, 2])
        self.assertEqual(self.verify(first.verification_token).status, "Cancelled")

    def test_pdfs_and_guest_verification_use_issued_snapshots(self):
        doc = self.issue()
        frappe.set_user("Administrator")
        frappe.db.savepoint("osduo_issuer_address")
        try:
            frappe.db.set_value("Address", self.issuer_address, "address_line1", "Changed after issue")
            doc.reload()
            url = "https://calibration.test/calibration-verification?token=" + doc.verification_token
            for render in (certificate_pdf, sticker_pdf):
                pdf = PdfReader(BytesIO(render(doc, url)))
                text = "\n".join(page.extract_text() for page in pdf.pages)
                self.assertIn(self.company, text)
                self.assertIn("Issuer Address at Issue", text)
                self.assertNotIn("Changed after issue", text)
                if render is certificate_pdf:
                    self.assertIn("Customer PO Number", text)
        finally:
            frappe.db.rollback(save_point="osduo_issuer_address")
        frappe.set_user("Guest")
        context = self.verify(doc.verification_token)
        self.assertEqual((context.status, context.issuer_name), ("Issued", self.company))
        self.assertEqual(context.certificate_number, doc.certificate_number)
        self.assertNotIn("customer", context)
        self.assertIsNone(self.verify("invalid").status)
        self.assertIsNone(self.verify("x" * 32).status)
        with self.assertRaises(frappe.PermissionError):
            download_pdf(doc.name)

    def test_legacy_issuer_patch_preserves_token(self):
        from osduo_calibration.patches.preserve_legacy_issuer import execute

        doc = self.issue()
        token = doc.verification_token
        frappe.set_user("Administrator")
        frappe.db.savepoint("osduo_legacy_issuer")
        try:
            frappe.db.set_value(doc.doctype, doc.name, {"issuer_name": None, "issuer_address": None})
            execute()
            self.assertIn("Trimaster", doc.reload().issuer_name.title())
            self.assertEqual(doc.verification_token, token)
            self.assertEqual(self.verify(token).status, "Issued")
        finally:
            frappe.db.rollback(save_point="osduo_legacy_issuer")
