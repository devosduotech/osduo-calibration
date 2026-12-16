import json
from io import BytesIO
from unicodedata import normalize
from unittest.mock import patch

import frappe
from frappe.handler import execute_cmd
from frappe.model.workflow import WorkflowTransitionError
from frappe.utils import add_days, getdate, nowdate
from pypdf import PdfReader

from erpnext.accounts.utils import get_fiscal_years
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

from osduo_calibration.api import download_pdf
from osduo_calibration.calculations import READINGS_BY_AXIS
from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import CalibrationCertificate
from osduo_calibration.install import WORKFLOW
from osduo_calibration.pdf import DeviationPlot, certificate_pdf, qr_widget, sticker_pdf
from osduo_calibration.workflow import (
    CANCELLED, DRAFT, ENGINEER, ISSUE, ISSUED, MANAGER, PENDING, RETURN, SEND,
)
from osduo_calibration.www.calibration_verification import get_context

try:
    from frappe.tests import IntegrationTestCase
except ImportError:  # Frappe v15
    from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

# The suite builds its own fixtures. Skip first-level links as well as
# ERPNext links: Frappe v16 follows Calibration Instrument into ERPNext's
# Customer and stock fixtures otherwise.
IGNORE_TEST_RECORD_DEPENDENCIES = [
    "Address", "Brand", "Calibration Device Model", "Calibration Device Type", "Calibration Instrument",
    "Calibration Master", "Calibration Procedure", "Calibration Reference Standard", "Company", "Customer",
    "Letter Head", "Reference Standard", "Sales Invoice", "Sales Order", "User", "Workflow State",
]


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
        cls.brand = frappe.get_doc(doctype="Brand", brand=f"OSDuo Brand {code}").insert().name
        cls.device_type = frappe.get_doc(doctype="Calibration Device Type", device_type=f"Height Gauge {code}").insert()
        cls.discipline = frappe.get_doc(doctype="Calibration Discipline", discipline_name=f"Dimension {code}").insert()
        cls.category = frappe.get_doc(doctype="Calibration Device Category", category_name=f"Precision {code}").insert()
        cls.device_model = frappe.get_doc(
            doctype="Calibration Device Model", model=f"HG {code}", device_type=cls.device_type.name,
            brand=cls.brand, discipline_link=cls.discipline.name, category_link=cls.category.name, measuring_axes=1,
            axis_configurations=[dict(measurement_group_link="Height", measuring_range="10 mm",
                                      least_count="0.001 mm", unit_system="Metric",
                                      expanded_uncertainty="1", mpe_base_um="2")],
        ).insert()
        cls.standard = frappe.get_doc(
            doctype="Calibration Reference Standard", standard_name=f"OSDuo Gauge {code}",
        ).insert().name
        cls.master = frappe.get_doc(
            doctype="Calibration Master", master_name=cls.standard, certificate_number=f"MASTER-{code}",
            serial_number=f"SERIAL-{code}", calibration_date=add_days(nowdate(), -365),
            next_due_date=add_days(nowdate(), 365),
        ).insert().name
        cls.procedure = cls.make_procedure(f"LAB-01 {code}")
        cls.method_standard = frappe.get_doc(
            doctype="Reference Standard", standard_name=f"ISO {code}",
        ).insert()
        cls.device_type.update(dict(calibration_procedure=cls.procedure.name, reference_standard=cls.method_standard.name,
                                    expanded_uncertainty_um="1", expanded_uncertainty_uin="1.25"))
        cls.device_type.save()
        cls.engineer = cls.make_user(f"cal-engineer-{code}@example.test", ENGINEER, "Sales User", "Accounts User")
        cls.manager = cls.make_user(f"cal-manager-{code}@example.test", MANAGER, "Sales User", "Accounts User")
        cls.sales_user = cls.make_user(f"cal-sales-{code}@example.test", "Sales Manager")

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, "Administrator")
        self.order = self.make_order()
        # Historical fixtures exercise certificates without a Model nominal plan.
        # Stub only plan initialization; the nominal-plan tests use the real path.
        self.legacy_fixture = patch.object(CalibrationCertificate, "read_model_nominal_plan", return_value=None)
        self.legacy_fixture.start()
        self.addCleanup(self.legacy_fixture.stop)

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
    def make_procedure(name=None, *, submit=True):
        doc = frappe.get_doc(
            doctype="Calibration Procedure", procedure_name=name or frappe.generate_hash(length=12),
            procedure="<h2>Measurement</h2><p>Record a reading at each approved point.</p>",
        ).insert()
        return doc.submit() if submit else doc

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
            address=self.address,
            calibration_date=nowdate(), issue_date=nowdate(), due_date=add_days(nowdate(), 30),
            brand=self.brand, device_type=self.device_type.name, device_model=self.device_model.name, oem_serial="001",
            least_count="0.001 mm", calibration_location="Lab", receipt_condition="Good",
            temperature="20",
            relative_humidity="40",
            results=[dict(measurement_group="Height", uncertainty_um="1",
                          coverage_factor="2", confidence_percent="95", calibration_master=self.master)],
            readings=[dict(nominal_mm="10", self_error_length="0",
                           series_1="10.001", series_2="10.001", series_3="10.001")],
        )
        values.update(overrides)
        if overrides.get("results") and "device_model" not in overrides:
            axes = [
                dict(axis_no=row.get("axis_number") or pos, measurement_group_link=row["measurement_group"],
                     unit_system=row.get("unit_system") or "Metric", measuring_range=row.get("measuring_range") or "10 mm",
                     least_count=row.get("least_count") or "0.001 mm", thermal_expansion=row.get("thermal_expansion"),
                     mpe_base_um=row.get("mpe_base_um", "2" if row["measurement_group"] in
                                         ("Height", "Frontal Squareness") else None),
                     mpe_divisor=row.get("mpe_divisor"))
                for pos, row in enumerate(values["results"], 1)
            ]
            values["device_model"] = self.make_model(axes).name
        if "customer_instrument" not in overrides:
            model = values["device_model"]
            existing = frappe.db.get_value("Calibration Instrument", {"device_model": model, "oem_serial": "001"})
            values["customer_instrument"] = existing or self.make_instrument(device_model=model, oem_serial="001").name
        return frappe.get_doc(values)

    def make_instrument(self, **overrides):
        values = dict(doctype="Calibration Instrument", customer=self.customer, customer_address=self.address,
                      device_model=self.device_model.name, oem_serial=frappe.generate_hash(length=12))
        return frappe.get_doc({**values, **overrides}).insert(ignore_permissions=True)

    def make_model(self, axes, **overrides):
        axes = [{"expanded_uncertainty": "1.25" if row.get("unit_system") == "Inches" else "1", **row} for row in axes]
        values = dict(doctype="Calibration Device Model", model=frappe.generate_hash(length=12),
                      device_type=self.device_type.name, brand=self.brand, measuring_axes=len(axes),
                      discipline_link=self.discipline.name, category_link=self.category.name, axis_configurations=axes)
        return frappe.get_doc({**values, **overrides}).insert(ignore_permissions=True)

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
        headers = [block["data"]["text"] for block in blocks if block["type"] == "header"]
        for title in ("Work &amp; Renewals", "Instrument Setup", "Calibration References"):
            self.assertTrue(any(title in header for header in headers))
        self.assertEqual(set(shortcuts), {
            block["data"]["shortcut_name"] for block in blocks if block["type"] == "shortcut"
        })
        self.assertEqual(shortcuts["Calibration Certificate"].link_to, "Calibration Certificate")
        self.assertEqual(shortcuts["Reference Standards"].link_to, "Reference Standard")
        self.assertEqual(shortcuts["Calibration Masters"].link_to, "Calibration Master")
        self.assertEqual(shortcuts["Calibration Procedures"].link_to, "Calibration Procedure")
        self.assertEqual(shortcuts["Measurement Groups"].link_to, "Calibration Measurement Group")
        for label, field, value in (
            ("Pending Approval", "workflow_state", PENDING),
            ("Issued Certificates", "docstatus", 1),
        ):
            self.assertEqual(json.loads(shortcuts[label].stats_filter), [
                ["Calibration Certificate", field, "=", value],
            ])

        meta = frappe.get_meta("Calibration Certificate")
        order = [field.fieldname for field in meta.fields if not field.hidden]
        details = order[order.index("certificate_details_section") + 1:order.index("customer_sales_section")]
        self.assertEqual(order[0], "naming_series")
        self.assertEqual(details[0], "issue_date")
        start = details.index("certificate_dates_column") + 1
        self.assertEqual(details[start:start + 2], ["calibration_date", "due_date"])
        self.assertEqual(meta.get_field("receipt_condition").label, "Instrument Condition on Receipt")
        self.assertEqual(meta.get_field("company").read_only_depends_on, "eval:!!doc.sales_order")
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
        self.assertEqual(tables, {*READINGS_BY_AXIS.values(), "results", "additional_masters", "traceability",
                                  "repeatability_readings"})
        self.assertFalse(meta.get_field("repeatability_readings").hidden)
        self.assertFalse(meta.get_field("repeatability_readings").allow_bulk_edit)
        self.assertIsNone(meta.get_field("repeatability_sheet"))
        repeatability_meta = frappe.get_meta("Calibration Repeatability Reading")
        self.assertTrue(repeatability_meta.editable_grid)
        for fieldname in ("repeatability_result_display", "rmpe_limit_display"):
            field = repeatability_meta.get_field(fieldname)
            self.assertTrue(field.read_only and field.is_virtual)
        self.assertFalse(meta.get_field("readings").allow_bulk_edit)
        self.assertTrue(frappe.get_meta("Calibration Master").get_field("readings").allow_bulk_edit)
        axes_meta = frappe.get_meta("Calibration Result")
        readings_meta = frappe.get_meta("Calibration Reading")
        self.assertTrue(axes_meta.get_field("axis_number").read_only)
        self.assertFalse(axes_meta.get_field("calibration_range").read_only)
        self.assertIsNone(axes_meta.get_field("load_master_readings"))
        self.assertTrue(axes_meta.get_field("master_certificate_no_snapshot").hidden)
        self.assertTrue(axes_meta.editable_grid and readings_meta.editable_grid)
        self.assertTrue(readings_meta.get_field("nominal_mm").read_only)
        self.assertTrue(readings_meta.get_field("self_error_length").read_only)
        self.assertFalse(readings_meta.get_field("series_1").read_only)
        model_meta = frappe.get_meta("Calibration Device Model")
        self.assertTrue(model_meta.get_field("axis_configurations").allow_bulk_edit)
        self.assertTrue(all(model_meta.get_field(f"axis_{axis}_nominal_sizes").allow_bulk_edit
                            for axis in READINGS_BY_AXIS))
        self.assertEqual([field.fieldname for field in model_meta.fields if not field.hidden], [
            "naming_series", "model", "brand", "device_type", "classification_column", "discipline_link", "category_link",
            "measuring_axes", "axis_configuration_section", "axis_configurations",
            "nominal_sizes_section", *(f"axis_{axis}_nominal_sizes" for axis in READINGS_BY_AXIS),
        ])
        for index in range(1, 4):
            field = readings_meta.get_field(f"series_{index}")
            self.assertEqual(field.label, f"Series {index}")
            self.assertTrue(field.in_list_view)

    def verification_context(self, token):
        frappe.local.form_dict = frappe._dict(token=token)
        context = frappe._dict()
        get_context(context)
        return context

    def verify(self, token):
        return frappe._dict(self.verification_context(token).calibration_verification or {})

    def test_optional_order_must_be_submitted_and_match(self):
        draft = self.make_order(submit=False)
        wrong = self.make_order(customer=self.other_customer)
        cancelled = self.make_order().cancel()
        frappe.set_user(self.engineer)
        for values, message in (
            ({"sales_order": draft.name}, "submitted Sales Order"),
            ({"sales_order": wrong.name}, "selected customer"),
            ({"sales_order": cancelled.name}, "cancelled document"),
        ):
            with self.subTest(values=values), self.assertRaisesRegex(frappe.ValidationError, message):
                self.make_certificate(**values).insert()
        doc = self.make_certificate().insert()
        self.assertEqual(doc.company, self.company)

    def test_certificate_dates_default_today_and_annual_due_date(self):
        from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import (
            default_due_date,
        )

        frappe.set_user(self.engineer)
        today = getdate(nowdate())
        doc = self.make_certificate(calibration_date=None, issue_date=None, due_date=None).insert().reload()
        self.assertEqual((doc.calibration_date, doc.issue_date), (today, today))
        self.assertEqual(doc.due_date, default_due_date(today))

        self.assertEqual(default_due_date("2026-12-12"), getdate("2027-12-11"))
        self.assertEqual(default_due_date("2028-02-29"), getdate("2029-02-27"))

    def test_due_date_follows_calibration_date_unless_overridden(self):
        from osduo_calibration.calibration.doctype.calibration_certificate.calibration_certificate import (
            default_due_date,
        )

        frappe.set_user(self.engineer)
        today = getdate(nowdate())
        doc = self.make_certificate(calibration_date=today, issue_date=today, due_date=None).insert()
        doc.calibration_date = add_days(today, -2)
        doc.save()
        self.assertEqual(doc.reload().due_date, default_due_date(add_days(today, -2)))

        manual_due_date = add_days(today, 30)
        doc.due_date = manual_due_date
        doc.save()
        doc.calibration_date = add_days(today, -1)
        doc.save()
        self.assertEqual(doc.reload().due_date, manual_due_date)

    def test_calibration_and_issue_date_validation(self):
        frappe.set_user(self.engineer)
        today = getdate(nowdate())
        tomorrow = add_days(today, 1)
        yesterday = add_days(today, -1)
        with self.assertRaisesRegex(frappe.ValidationError, "Calibration date cannot be in the future"):
            self.make_certificate(calibration_date=tomorrow, issue_date=tomorrow).insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Issue date must be on or after the calibration date"):
            self.make_certificate(calibration_date=today, issue_date=yesterday).insert()

        doc = self.make_certificate(calibration_date=today, issue_date=today).insert()
        doc.issue_date = yesterday
        with self.assertRaisesRegex(frappe.ValidationError, "Issue date must be on or after the calibration date"):
            doc.save()
        doc.reload()
        doc.calibration_date = doc.issue_date = tomorrow
        with self.assertRaisesRegex(frappe.ValidationError, "Calibration date cannot be in the future"):
            doc.save()

    def test_order_supplies_customer_address_company_and_po(self):
        order = self.make_order(customer_address=self.address, po_no="CUSTOMER-PO-42")
        frappe.set_user(self.engineer)
        doc = self.make_certificate(
            sales_order=order.name, customer=None, address=None, company=self.other_company,
            customer_reference="wrong",
        ).insert()
        self.assertEqual((doc.customer, doc.address, doc.company, doc.customer_reference),
                         (self.customer, self.address, self.company, "CUSTOMER-PO-42"))
        doc.company = self.other_company
        doc.save()
        self.assertEqual(doc.reload().company, self.company)
        doc.sales_order = None
        doc.company = self.other_company
        doc.save()
        self.assertEqual(doc.reload().company, self.other_company)

    def test_instrument_identity_is_unique_across_customers_and_site_must_match(self):
        instrument = self.make_instrument(oem_serial=" OEM-123 ")
        self.assertRegex(instrument.name, r"^CAL-INS-\d{5,}$")
        self.assertEqual(instrument.oem_serial, "OEM-123")
        with self.assertRaisesRegex(frappe.ValidationError, "already uses this Model"):
            self.make_instrument(customer=self.other_customer, customer_address=None, oem_serial="oem-123")
        with self.assertRaisesRegex(frappe.ValidationError, "active site address"):
            self.make_instrument(customer=self.other_customer)
        with self.assertRaisesRegex(frappe.ValidationError, "Enter an OEM Serial Number"):
            self.make_instrument(oem_serial="   ")

    def test_instrument_shows_device_title_and_is_searchable_by_serial_and_model(self):
        from frappe.desk.search import search_link

        model = self.make_model([dict(measurement_group_link="Height", unit_system="Metric", measuring_range="50 mm")],
                                model="Gauge Search " + frappe.generate_hash(length=8))
        instrument = self.make_instrument(device_model=model.name, oem_serial="SN-" + frappe.generate_hash(length=8))
        instrument.reload()
        self.assertEqual(instrument.device_type_title, self.device_type.device_type)
        self.assertEqual(instrument.instrument_title, f"{model.model} · {instrument.oem_serial}")
        frappe.set_user(self.engineer)
        for term in (instrument.oem_serial, model.model):
            match = next(row for row in search_link("Calibration Instrument", term) if row["value"] == instrument.name)
            self.assertEqual(match["label"], instrument.instrument_title)
        frappe.set_user("Administrator")
        model.model = "Updated " + model.model
        model.save()
        self.assertEqual(instrument.reload().model_number, model.model)

    def test_device_references_default_from_device_type_and_keep_existing(self):
        from osduo_calibration.device_catalog import get_certificate_model_setup

        device = frappe.get_doc(doctype="Calibration Device Type", device_type=frappe.generate_hash(length=12)).insert()
        model = self.make_model([dict(measurement_group_link="Height", unit_system="Metric", measuring_range="50 mm",
                                      expanded_uncertainty=None)],
                                device_type=device.name)
        instrument = self.make_instrument(device_model=model.name)
        procedure = self.make_procedure()
        standard = frappe.get_doc(
            doctype="Reference Standard", standard_name=frappe.generate_hash(length=12),
        ).insert()
        values = dict(customer_instrument=instrument.name)
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "Set a Calibration Procedure"):
            self.make_certificate(**values).insert()
        frappe.set_user("Administrator")
        device.update(dict(calibration_procedure=procedure.name, reference_standard=standard.name)).save()
        device.db_set("expanded_uncertainty_um", "75")  # Old Device Type data must never fill the axis.
        frappe.set_user(self.engineer)
        self.assertIsNone(get_certificate_model_setup(model.name)["axes"][0]["uncertainty_um"])
        with self.assertRaisesRegex(frappe.ValidationError, "Set Expanded Uncertainty .* Axis 1"):
            self.make_certificate(**values).insert()
        frappe.set_user("Administrator")
        model.axis_configurations[0].expanded_uncertainty = "1.5"
        model.save()
        frappe.set_user(self.engineer)
        defaults = get_certificate_model_setup(model.name)["references"]
        self.assertEqual(defaults["calibration_procedure"], {"name": procedure.name, "label": procedure.procedure_name})
        self.assertEqual(defaults["reference_standard"]["name"], standard.name)
        doc = self.make_certificate(**values).insert()
        axis = doc.results[0]
        self.assertEqual((axis.calibration_procedure, axis.device_reference_standard, axis.uncertainty_um),
                         (procedure.name, standard.name, "1.5"))

        frappe.set_user("Administrator")
        second = self.make_procedure()
        device.calibration_procedure = second.name
        device.expanded_uncertainty_um = "85"
        device.save()
        frappe.set_user(self.engineer)
        fresh = self.make_certificate(**values)
        fresh.results[0].device_reference_standard = self.method_standard.name
        fresh.results[0].uncertainty_um = "9"
        axis = fresh.insert().results[0]
        self.assertEqual((axis.calibration_procedure, axis.device_reference_standard, axis.uncertainty_um),
                         (second.name, standard.name, "1.5"))
        axis = doc.save().results[0]
        self.assertEqual((axis.calibration_procedure, axis.uncertainty_um), (procedure.name, "1.5"))

    def test_controlled_procedure_amendment_preserves_issued_reference(self):
        frappe.set_user(self.manager)
        procedure = self.make_procedure(submit=False)
        device = frappe.get_doc(
            doctype="Calibration Device Type", device_type=frappe.generate_hash(length=12),
            calibration_procedure=procedure.name, reference_standard=self.method_standard.name,
            expanded_uncertainty_um="1",
        )
        with self.assertRaisesRegex(frappe.ValidationError, "submitted Calibration Procedure"):
            device.insert()
        self.assertEqual(frappe.get_meta(procedure.doctype).get_field("procedure").fieldtype, "Text Editor")
        procedure.procedure += "<p><strong>Review the reference certificate.</strong></p>"
        procedure.save().submit()
        procedure.procedure = "<p>Unapproved alteration</p>"
        with self.assertRaises(frappe.UpdateAfterSubmitError):
            procedure.save()
        device.insert()
        model = self.make_model([dict(measurement_group_link="Height", unit_system="Metric",
                                      measuring_range="10 mm", mpe_base_um="2")], device_type=device.name)
        instrument = self.make_instrument(device_model=model.name)
        issued = self.issue(customer_instrument=instrument.name, device_model=model.name)
        frappe.set_user(self.engineer)
        pending = self.make_certificate(customer_instrument=instrument.name, device_model=model.name).insert()
        self.action(pending, SEND, self.engineer)

        frappe.set_user(self.manager)
        procedure.reload().cancel()
        self.assertEqual(issued.reload().workflow_state, ISSUED)
        self.assertEqual(issued.results[0].procedure_revision_snapshot, procedure.name)
        with self.assertRaisesRegex(frappe.ValidationError, "submitted Calibration Procedure"):
            self.action(pending, ISSUE, self.manager)
        self.action(pending.reload(), RETURN, self.manager)

        revision = frappe.copy_doc(procedure)
        revision.docstatus = 0
        revision.amended_from = procedure.name
        revision.procedure = "<p>Revised instructions.</p>"
        revision.insert().submit()
        self.assertNotEqual(revision.name, procedure.name)
        self.assertEqual(revision.procedure_name, procedure.procedure_name)
        device.calibration_procedure = revision.name
        device.save()
        frappe.set_user(self.engineer)
        pending.set("readings", [])
        pending.save()
        self.assertEqual(pending.results[0].calibration_procedure, revision.name)
        newer = self.issue(customer_instrument=instrument.name, device_model=model.name)
        self.assertEqual(newer.results[0].procedure_revision_snapshot, revision.name)
        url = "https://example.test/verify"
        original_pdf = PdfReader(BytesIO(certificate_pdf(issued.reload(), url)))
        self.assertIn(procedure.name, " ".join(original_pdf.pages[1].extract_text().split()))
        self.assertNotIn(revision.name, " ".join(original_pdf.pages[1].extract_text().split()))

    def test_procedure_body_migration_preserves_plain_text_and_draft_status(self):
        from osduo_calibration.patches.convert_procedure_bodies_to_rich_text import execute

        draft = self.make_procedure(submit=False)
        frappe.db.set_value(draft.doctype, draft.name, "procedure", "First line\n\nCheck A < B")
        frappe.db.savepoint("procedure_body_migration")
        try:
            execute()
            execute()
            self.assertEqual(draft.reload().procedure, "<p>First line</p><p><br></p><p>Check A &lt; B</p>")
            self.assertEqual(draft.docstatus, 0)
        finally:
            frappe.db.rollback(save_point="procedure_body_migration")

    def test_model_supplies_distinct_uncertainties_on_same_unit_axes(self):
        from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import certificate_defaults
        from osduo_calibration.print_formats import calibration_print_data

        model = self.make_model([
            dict(measurement_group_link="Height", unit_system="Metric", measuring_range="10 mm",
                 mpe_base_um="2", expanded_uncertainty="4.52"),
            dict(measurement_group_link="Frontal Squareness", unit_system="Metric", measuring_range="20 mm",
                 mpe_base_um="8", expanded_uncertainty="4.08"),
        ])
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        selection = certificate_defaults(instrument.name)
        frappe.local.form_dict = frappe._dict(model_name=selection["device_model"])
        with patch.object(frappe.handler, "is_valid_http_method", return_value=None):
            preview = execute_cmd("osduo_calibration.device_catalog.get_certificate_model_setup")["axes"]
        self.assertEqual([(axis["axis_number"], axis["measurement_group"], axis["uncertainty_um"]) for axis in preview],
                         [(1, "Height", "4.52"), (2, "Frontal Squareness", "4.08")])
        draft = self.make_certificate(
            device_model=model.name, customer_instrument=instrument.name,
            results=[dict(axis_number=1, calibration_master=self.master, uncertainty_um="99"),
                     dict(axis_number=2, calibration_master=self.master, uncertainty_um="99")],
            axis_2_readings=[dict(nominal_mm="10", self_error_length="0", series_1="0.001")],
        ).insert()
        self.assertEqual([row.uncertainty_um for row in draft.results], ["4.52", "4.08"])
        self.action(draft, SEND, self.engineer)
        frappe.set_user(self.manager)
        model.axis_configurations[0].expanded_uncertainty = "3"
        model.save()
        issued = self.action(draft, ISSUE, self.manager)
        self.assertEqual([row.uncertainty_um for row in issued.results], ["4.52", "4.08"])
        self.assertEqual([axis["uncertainty"].split()[0] for axis in calibration_print_data(issued.name)["axes"]],
                         ["±4.52", "±4.08"])
        text = " ".join(PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
                        .pages[1].extract_text().split())
        self.assertIn("±4.52 µm", text)
        self.assertIn("±4.08 µm", text)

    def test_saved_draft_refreshes_model_axis_uncertainty_before_approval(self):
        model = self.make_model([
            dict(measurement_group_link="Height", unit_system="Metric", measuring_range="10 mm", mpe_base_um="2"),
            dict(measurement_group_link="X Axis", unit_system="Metric", measuring_range="20 mm"),
        ])
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        draft = self.make_certificate(
            device_model=model.name, customer_instrument=instrument.name,
            results=[dict(axis_number=1, calibration_master=self.master),
                     dict(axis_number=2, calibration_master=self.master)],
            axis_2_readings=[dict(nominal_mm="10", self_error_length="0", series_1="10.003")],
        ).insert()
        self.assertEqual([row.uncertainty_um for row in draft.results], ["1", "1"])
        readings = [row.name for row in draft.readings + draft.axis_2_readings]

        frappe.set_user(self.manager)
        model.axis_configurations[0].expanded_uncertainty = "1.7"
        model.axis_configurations[1].expanded_uncertainty = "2.9"
        model.save()
        frappe.set_user(self.engineer)
        draft.results[0].uncertainty_um = "99"  # The server uses the Model, not a client value.
        draft.save().reload()
        self.assertEqual([row.uncertainty_um for row in draft.results], ["1.7", "2.9"])
        self.assertEqual([row.name for row in draft.readings + draft.axis_2_readings], readings)

        frappe.set_user(self.manager)
        model.axis_configurations[0].expanded_uncertainty = "1.8"
        # Changing the catalog unit must not affect the original Metric axis.
        model.axis_configurations[1].update({"unit_system": "Inches", "expanded_uncertainty": "42"})
        model.save()
        with self.assertRaisesRegex(frappe.ValidationError, "Axis 2.*matching unit system"):
            self.action(draft, SEND, self.engineer)
        frappe.set_user(self.manager)
        model.axis_configurations[1].update({"unit_system": "Metric", "expanded_uncertainty": "2.9"})
        model.save()
        draft.reload()
        pending = self.action(draft, SEND, self.engineer)
        self.assertEqual([(row.unit_system, row.uncertainty_um) for row in pending.results],
                         [("Metric", "1.8"), ("Metric", "2.9")])

    def test_selected_company_address_is_validated_and_printed_from_snapshot(self):
        from osduo_calibration.print_formats import calibration_print_data

        address = frappe.get_doc(
            doctype="Address", address_title="Other Issuer Site", address_type="Office",
            address_line1="Issuer Branch at Issue", city="Pune", country="India",
            links=[dict(link_doctype="Company", link_name=self.company)],
        ).insert()
        wrong = self.make_address(self.other_company, "Company", "Unrelated Company Site")
        disabled = frappe.copy_doc(address)
        disabled.address_title = "Inactive Company Site"
        disabled.disabled = 1
        disabled.insert()
        frappe.set_user(self.engineer)
        for invalid in (self.address, wrong, disabled.name):
            with self.assertRaisesRegex(frappe.ValidationError, "active Company Address"):
                self.make_certificate(company_address=invalid).insert()
        draft = self.make_certificate(company_address=address.name).insert()
        self.action(draft, SEND, self.engineer)
        self.assertEqual(draft.company, self.company)  # From the Sales Order.

        get_doc = frappe.get_doc

        def company_with_footer(*args, **kwargs):
            doc = get_doc(*args, **kwargs)
            if doc.doctype == "Company" and doc.name == self.company:
                doc.custom_footer_html = "<p>Approved lab footer</p>"
            return doc

        with patch.object(frappe, "get_doc", side_effect=company_with_footer):
            issued = self.action(draft, ISSUE, self.manager)
        frappe.db.set_value(address.doctype, address.name, "address_line1", "Changed live address")
        issued.reload()
        self.assertEqual(issued.company_address, address.name)
        self.assertIn("Issuer Branch at Issue", issued.issuer_address)
        self.assertEqual(issued.letter_footer_text, "Approved lab footer")
        url = calibration_print_data(issued.name)["verification_url"]
        for render in (certificate_pdf, sticker_pdf):
            pdf = PdfReader(BytesIO(render(issued, url)))
            text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
            self.assertIn("Issuer Branch at Issue", text)
            self.assertNotIn("Changed live address", text)

    def test_instrument_is_required_for_new_certificates_but_not_legacy_amendments(self):
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "Select a registered Customer Instrument"):
            self.make_certificate(customer_instrument=None).insert()
        legacy = self.make_certificate().insert()
        frappe.db.set_value(legacy.doctype, legacy.name, "customer_instrument", None)
        self.action(legacy.reload(), SEND, self.engineer)
        self.action(legacy, ISSUE, self.manager)
        legacy.cancel()
        frappe.set_user(self.engineer)
        amended = self.make_certificate(customer_instrument=None, amended_from=legacy.name).insert()
        self.assertFalse(amended.customer_instrument)

    def test_certificate_sources_instrument_fields_and_keeps_owner_snapshot_after_transfer(self):
        from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import calibration_history

        new_site = self.make_address(self.other_customer, "Customer", "Owner after transfer")
        instrument = self.make_instrument(asset_tag="SITE-1")
        wrong_order = self.make_order(customer=self.other_customer)
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "Sales Order must belong"):
            self.make_certificate(customer_instrument=instrument.name, sales_order=wrong_order.name).insert()
        doc = self.issue(customer_instrument=instrument.name, customer=None, address=None, device_model=None,
                         device_type=None, oem_serial="not authoritative")
        self.assertEqual((doc.customer, doc.address, doc.device_model, doc.oem_serial, doc.asset_tag),
                         (self.customer, self.address, self.device_model.name, instrument.oem_serial, "SITE-1"))
        instrument.reload().update({"customer": self.other_customer, "customer_address": new_site, "asset_tag": "SITE-2"})
        instrument.save()
        self.assertEqual(doc.reload().customer, self.customer)
        doc.cancel()
        other_instrument = self.make_instrument()
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "original Customer Instrument"):
            self.make_certificate(amended_from=doc.name, customer_instrument=other_instrument.name).insert()
        next_doc = self.issue(customer_instrument=instrument.name, sales_order=wrong_order.name, address=None)
        self.assertEqual((next_doc.customer, next_doc.address, next_doc.asset_tag), (self.other_customer, new_site, "SITE-2"))
        overview = calibration_history(instrument.name)
        history = overview["records"]
        self.assertEqual(overview["summary"]["certificate"], next_doc.name)
        self.assertEqual([row.name for row in history], [next_doc.name, doc.name])
        self.assertEqual(history[1].customer_name, doc.customer_name)
        self.assertEqual(history[1].workflow_state, CANCELLED)

    def test_onboarding_baseline_locks_after_issue_even_if_cancelled(self):
        today = getdate()
        with self.assertRaisesRegex(frappe.ValidationError, "Initial Next Due On must be after"):
            self.make_instrument(initial_calibration_date=today, initial_due_date=today)
        instrument = self.make_instrument(initial_calibration_date=add_days(today, -180),
                                          initial_due_date=add_days(today, 7), initial_lab="Initial Lab",
                                          baseline_locked=0)
        frappe.set_user(self.manager)
        instrument.initial_due_date = add_days(today, 10)
        instrument.save()
        doc = self.issue(customer_instrument=instrument.name)
        self.assertTrue(instrument.reload().baseline_locked)
        doc.cancel()
        instrument.baseline_locked = 0
        instrument.initial_due_date = add_days(today, 20)
        with self.assertRaisesRegex(frappe.ValidationError, "Initial calibration details are locked"):
            instrument.save()
        self.assertEqual(getdate(instrument.reload().initial_due_date), add_days(today, 10))

    def test_default_onboarding_lock_does_not_disable_initial_reminders(self):
        from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import calibration_history

        due = add_days(getdate(), 4)
        instrument = self.make_instrument(initial_due_date=due)
        self.assertTrue(instrument.reload().baseline_locked)
        self.assertFalse(instrument.has_issued_certificate)
        summary = calibration_history(instrument.name)["summary"]
        self.assertEqual(getdate(summary["due_date"]), getdate(due))
        self.assertFalse(summary["needs_review"])
        instrument.baseline_locked = 0
        instrument.initial_due_date = add_days(getdate(), 5)
        with self.assertRaisesRegex(frappe.ValidationError, "locked"):
            instrument.save()

    def test_device_reference_migration_preserves_issued_snapshots_and_backfills_links(self):
        from osduo_calibration.patches.prepare_device_reference_selection import execute as prepare
        from osduo_calibration.patches.set_device_type_reference_defaults import execute

        device_type = frappe.get_doc(
            doctype="Calibration Device Type", device_type=frappe.generate_hash(length=12),
            calibration_procedure=self.procedure.name, reference_standard=self.method_standard.name,
            expanded_uncertainty_um="1",
        ).insert()
        model = self.make_model([dict(measurement_group_link="Height", measuring_range="10 mm",
                                      unit_system="Metric", mpe_base_um="2")], device_type=device_type.name)
        instrument = self.make_instrument(device_model=model.name, initial_due_date=add_days(nowdate(), 5))
        legacy_procedure = frappe.get_doc(
            doctype="Calibration Procedure", procedure_name=frappe.generate_hash(length=12),
        ).insert()
        legacy_standard = frappe.get_doc(
            doctype="Reference Standard", standard_name=frappe.generate_hash(length=12),
        ).insert()
        issued = self.issue(customer_instrument=instrument.name)
        snapshot = (issued.results[0].procedure_name_snapshot, issued.results[0].standard_name_snapshot,
                    issued.verification_token)
        frappe.set_user("Administrator")
        frappe.db.set_value(issued.doctype, issued.name, {"procedure_reference": legacy_procedure.procedure_name,
                                                         "reference_method": legacy_standard.standard_name})
        frappe.db.set_value(instrument.doctype, instrument.name,
                            {"instrument_title": None, "model_number": None, "has_issued_certificate": 0})
        frappe.db.set_value(device_type.doctype, device_type.name,
                            {"calibration_procedure": None, "reference_standard": None})
        for name in (legacy_standard.name, self.method_standard.name):
            frappe.get_doc(doctype="Calibration Device Applicability", parent=name, parenttype="Reference Standard",
                           parentfield="device_types", device_type=device_type.name).db_insert()
        prepare()
        execute()
        device = device_type.reload()
        self.assertEqual(device.calibration_procedure, legacy_procedure.name)
        self.assertFalse(device.reference_standard)
        device.calibration_procedure = self.procedure.name
        device.save()
        execute()
        self.assertEqual(device.reload().calibration_procedure, self.procedure.name)
        instrument.reload()
        self.assertTrue(instrument.has_issued_certificate)
        self.assertEqual(instrument.model_number, model.model)
        issued.reload()
        self.assertEqual((issued.results[0].procedure_name_snapshot, issued.results[0].standard_name_snapshot,
                          issued.verification_token), snapshot)

    def test_due_report_uses_non_overlapping_buckets_and_keeps_out_for_calibration(self):
        from osduo_calibration.calibration.report.calibration_due_reminders.calibration_due_reminders import execute

        today = getdate()
        cases = ((-1, "Overdue"), (0, "Due in 0–7 Days"), (7, "Due in 0–7 Days"),
                 (8, "Due in 8–30 Days"), (30, "Due in 8–30 Days"), (31, None), (None, "Unscheduled"))
        instruments = [
            self.make_instrument(initial_due_date=add_days(today, days) if days is not None else None,
                                 instrument_status="Out for Calibration" if days == 7 else "Active")
            for days, _ in cases
        ]
        retired = self.make_instrument(initial_due_date=today, instrument_status="Retired")
        frappe.set_user(self.engineer)
        _, data = execute({"customer": self.customer})
        by_id = {row["instrument"]: row for row in data}
        for instrument, (days, label) in zip(instruments, cases):
            if label:
                self.assertEqual((by_id[instrument.name]["bucket"], by_id[instrument.name]["days_left"]), (label, days))
            else:
                self.assertNotIn(instrument.name, by_id)
        self.assertEqual(by_id[instruments[2].name]["instrument_status"], "Out for Calibration")
        self.assertNotIn(retired.name, by_id)
        _, filtered = execute({"customer": self.customer, "bucket": "Due in 8–30 Days"})
        self.assertTrue(filtered)
        self.assertTrue(all(row["bucket"] == "Due in 8–30 Days" for row in filtered))

    def test_due_report_collapses_amendments_before_ordering_calibration_events(self):
        from osduo_calibration.calibration.report.calibration_due_reminders.calibration_due_reminders import execute

        today = getdate()
        instrument = self.make_instrument(initial_due_date=add_days(today, 4))
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12), certificate_number="EVENT-TEST",
            calibration_date=add_days(today, -60), next_due_date=add_days(today, 30),
        ).insert()

        def issue_event(days, due, parent=None):
            frappe.set_user(self.engineer)
            draft = self.make_certificate(customer_instrument=instrument.name, calibration_date=add_days(today, days),
                                          due_date=add_days(today, due), amended_from=parent)
            draft.results[0].calibration_master = master.name
            draft.insert()
            self.action(draft, SEND, self.engineer)
            return self.action(draft, ISSUE, self.manager)

        def report_row():
            _, data = execute({"customer": self.customer})
            return next(row for row in data if row["instrument"] == instrument.name)

        old = issue_event(-12, 9)
        old.cancel()
        self.assertEqual((report_row()["bucket"], report_row()["due_date"]), ("Needs Review", None))
        replacement = issue_event(-12, 10, old.name)
        self.assertEqual(report_row()["certificate"], replacement.name)
        recent = issue_event(-3, 7)
        replacement.cancel()
        issue_event(0, 25, replacement.name)  # A late correction to the older chain is not a new event.
        reminder = report_row()
        self.assertEqual((reminder["certificate"], reminder["bucket"], reminder["days_left"]),
                         (recent.name, "Due in 0–7 Days", 7))

    def test_calibration_range_prints_without_changing_axis_calculations(self):
        model = self.make_model([dict(measurement_group_link="Height", measuring_range="10 mm", unit_system="Metric",
                                      mpe_base_um="2", mpe_divisor="20")])
        frappe.set_user(self.engineer)
        draft = self.make_certificate(device_model=model.name)
        draft.results[0].calibration_range = "5 to 20 mm"
        draft.insert()
        self.assertEqual(draft.readings[0].deviation_um, 1)
        self.assertEqual(DeviationPlot(draft.readings, draft.results[0]).bounds, [(10, 2.5)])
        self.action(draft, SEND, self.engineer)
        self.action(draft, ISSUE, self.manager)
        pdf = PdfReader(BytesIO(certificate_pdf(draft, "https://example.test/verify")))
        text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
        self.assertIn("Calibration Range 5 to 20 mm", text)

    def test_certificate_without_order_and_manual_customer_address(self):
        frappe.set_user("Administrator")
        wrong_address = self.make_address(self.other_customer, "Customer", "Unrelated Address")
        invoice = make_sales_invoice(self.order.name).insert().submit()
        frappe.set_user(self.engineer)
        # A configured ERPNext default Company can fill this field on insert.
        draft = self.make_certificate(sales_order=None, company=self.company).insert()
        draft.company = None
        with self.assertRaisesRegex(frappe.ValidationError, "issuing Company"):
            draft.save()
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
        with self.assertRaisesRegex(frappe.ValidationError, "not Administrator"):
            self.make_certificate(calibrated_by_user="Administrator").insert()
        doc = self.issue()
        self.assertEqual(doc.calibrated_by_user, self.engineer)
        self.assertEqual(doc.calibrated_by, get_fullname(self.engineer))

    def test_issuance_requires_engineers_profile_name(self):
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        self.action(draft, SEND, self.engineer)
        name = frappe.db.get_value("User", self.engineer, "full_name")
        frappe.db.set_value("User", self.engineer, "full_name", "Administrator")
        try:
            with self.assertRaisesRegex(frappe.ValidationError, "actual full name"):
                self.action(draft, ISSUE, self.manager)
        finally:
            frappe.db.set_value("User", self.engineer, "full_name", name)
        issued = self.action(draft.reload(), ISSUE, self.manager)
        self.assertEqual(issued.calibrated_by, name)
        text = PdfReader(BytesIO(sticker_pdf(issued, "https://example.test/verify"))).pages[0].extract_text()
        self.assertIn(name, text)

    def test_device_type_accreditation_validity_and_issued_snapshot(self):
        frappe.db.savepoint("test_device_accreditation")
        try:
            frappe.db.set_value("Calibration Device Type", self.device_type.name, {
                "ulr_number": "ULR-42", "ulr_valid_till": add_days(nowdate(), -1), "cc_number": "CC-1234",
            })
            frappe.set_user(self.engineer)
            doc = self.make_certificate(ulr_number="manual").insert()
            self.assertEqual(doc.ulr_number, "ULR-42")
            self.action(doc, SEND, self.engineer)
            with self.assertRaisesRegex(frappe.ValidationError, "not valid on the certificate issue date"):
                self.action(doc, ISSUE, self.manager)
            frappe.db.set_value("Calibration Device Type", self.device_type.name, "ulr_valid_till", nowdate())
            self.action(doc.reload(), ISSUE, self.manager)
            frappe.db.set_value("Calibration Device Type", self.device_type.name,
                                {"ulr_number": "NEW-ULR", "cc_number": "CC-9999"})
            self.assertEqual(doc.reload().ulr_number, "ULR-42")
            self.assertEqual((str(doc.ulr_valid_till), doc.cc_number), (nowdate(), "CC-1234"))
            self.assertEqual(self.verify(doc.verification_token).ulr_number, "ULR-42")
            text = PdfReader(BytesIO(certificate_pdf(doc, "https://example.test/verify"))).pages[0].extract_text()
            for value in ("ULR-42", "Calibration ULR Valid Till", "CC-1234"):
                self.assertIn(value, " ".join(text.split()))
        finally:
            frappe.db.rollback(save_point="test_device_accreditation")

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
        self.assertFalse(frappe.db.get_value("Workflow", WORKFLOW, "override_status"))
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

    def test_naming_settings_assign_the_document_id_at_first_save(self):
        from frappe.core.doctype.document_naming_settings.document_naming_settings import (
            DocumentNamingSettings,
        )

        series = "CALTEST-.####"
        frappe.db.savepoint("test_certificate_series")
        try:
            DocumentNamingSettings.set_series_options_in_meta(
                frappe.get_doc("Document Naming Settings"), "Calibration Certificate", series,
            )
            frappe.set_user(self.engineer)
            doc = self.make_certificate(certificate_number="NOT-A-SERIES-NUMBER").insert()
            self.assertRegex(doc.name, r"^CALTEST-\d{4}$")
            self.assertFalse(doc.certificate_number)
            self.action(doc, SEND, self.engineer)
            self.assertFalse(doc.certificate_number)
            self.action(doc, ISSUE, self.manager)
            self.assertRegex(doc.certificate_number, r"^CALTEST-\d{4}$")
            self.assertEqual(doc.name, doc.certificate_number)
        finally:
            frappe.db.rollback(save_point="test_certificate_series")
            frappe.clear_cache(doctype="Calibration Certificate")

    def test_prefix_only_series_uses_five_digits_and_legacy_draft_id_is_preserved(self):
        from frappe.core.doctype.document_naming_settings.document_naming_settings import DocumentNamingSettings

        frappe.db.savepoint("test_legacy_certificate_id")
        try:
            DocumentNamingSettings.set_series_options_in_meta(
                frappe.get_doc("Document Naming Settings"), "Calibration Certificate", "LABTEST-",
            )
            frappe.set_user(self.engineer)
            doc = self.make_certificate().insert()
            self.assertRegex(doc.name, r"^LABTEST-\d{5}$")
            original_id = doc.name
            frappe.db.set_value(doc.doctype, original_id, "series_document_id", 0)
            self.action(doc.reload(), SEND, self.engineer)
            self.action(doc, ISSUE, self.manager)
            self.assertEqual(doc.name, original_id)
            self.assertRegex(doc.certificate_number, r"^LABTEST-\d{5}$")
            self.assertNotEqual(doc.certificate_number, original_id)
        finally:
            frappe.db.rollback(save_point="test_legacy_certificate_id")
            frappe.clear_cache(doctype="Calibration Certificate")

    def test_certificate_form_groups_fields_and_hides_accreditation(self):
        meta = frappe.get_meta("Calibration Certificate")
        for fieldname in ("ulr_number", "ulr_valid_till", "cc_number", "procedure_reference", "reference_method",
                          "traceability"):
            self.assertTrue(meta.get_field(fieldname).hidden)
        reading_meta = frappe.get_meta("Calibration Reading")
        for fieldname in ("measurement_group", "self_error_um", "deviation_um"):
            self.assertTrue(reading_meta.get_field(fieldname).hidden)
        for fieldname in ("self_error_length", "deviation_length"):
            self.assertFalse(reading_meta.get_field(fieldname).hidden)
            self.assertFalse(reading_meta.get_field(fieldname).depends_on)
        self.assertFalse(meta.get_field("letter_head").hidden)
        self.assertEqual([row.fieldname for row in meta.fields[-2:]], ["notes_section", "report_notes"])
        self.assertEqual(meta.get_field("report_notes").label, "Calibration Notes")
        self.assertEqual(meta.get_field("conditions_section").label, "Calibration and Environment Details")
        expected = {
            "customer_sales_section": [["customer", "address"], ["sales_order", "customer_reference", "sales_invoice"],
                                       ["company", "company_address"]],
            "device_section": [["customer_instrument"],
                               ["device_type", "instrument_type", "brand", "instrument_make", "device_model",
                                "instrument_model"], ["oem_serial", "asset_tag"], ["measuring_axes", "receipt_condition"]],
            "conditions_section": [["discipline", "category"], ["calibration_location"],
                                   ["temperature", "relative_humidity"]],
        }
        actual = {}
        columns = None
        for field in meta.fields:
            if field.fieldtype == "Section Break":
                columns = actual.setdefault(field.fieldname, [[]]) if field.fieldname in expected else None
            elif columns is not None:
                if field.fieldtype == "Column Break":
                    columns.append([])
                elif not field.hidden:
                    columns[-1].append(field.fieldname)
        self.assertEqual(actual, expected)

    def test_certificate_pdf_uses_inter_and_centers_measurements_with_signature_space(self):
        from reportlab.lib.enums import TA_CENTER

        from osduo_calibration import pdf_reference
        from osduo_calibration.pdf import WIDTH

        doc = self.issue(report_notes="Checked at the customer's site.")
        centered_tables = []
        build_grid = pdf_reference.grid

        def capture_grid(*args, **kwargs):
            result = build_grid(*args, **kwargs)
            if kwargs.get("center_values"):
                centered_tables.append(result)
            return result

        with patch.object(pdf_reference, "grid", side_effect=capture_grid):
            pdf = PdfReader(BytesIO(certificate_pdf(doc, "https://example.test/verify")))
        for page in pdf.pages:
            fonts = {str(font.get_object()["/BaseFont"]).split("+")[-1]
                     for font in page["/Resources"]["/Font"].get_object().values()}
            self.assertEqual(fonts, {"Inter-Regular", "Inter-Bold"})
        self.assertIn("CALIBRATION NOTES", pdf.pages[1].extract_text())
        self.assertIn("Checked at the customer's site.", pdf.pages[1].extract_text())
        specs, readings = centered_tables
        self.assertEqual(specs._cellvalues[0][1][0].style.alignment, TA_CENTER)
        for cell in readings._cellvalues[1]:
            self.assertEqual(cell[0].style.alignment, TA_CENTER)
        signoffs = pdf_reference.signature_table(doc.calibrated_by, doc.authorized_by)
        signoffs.wrap(WIDTH, 100)
        for cell, name in zip(signoffs._cellvalues[1], (doc.calibrated_by, doc.authorized_by)):
            self.assertGreaterEqual(cell[0].height, 28)
            self.assertEqual(cell[1].getPlainText(), name)

    def test_company_letter_head_defaults_can_be_overridden_and_freezes_at_issue(self):
        def new_head(text):
            head = frappe.get_doc(doctype="Letter Head", letter_head_name=frappe.generate_hash(length=12)).insert()
            head.source = "HTML"
            head.content = text
            return head.save()

        default = new_head("<p>Company default heading</p>")
        override = new_head("<p>Alternate issued heading</p><p>Lab office</p>")
        old_default = frappe.db.get_value("Company", self.company, "default_letter_head")
        self.addCleanup(frappe.db.set_value, "Company", self.company, "default_letter_head", old_default)
        frappe.db.set_value("Company", self.company, "default_letter_head", default.name)
        frappe.set_user(self.engineer)
        doc = self.make_certificate().insert()
        self.assertEqual(doc.letter_head, default.name)
        doc.letter_head = override.name
        doc.save()
        self.action(doc, SEND, self.engineer)
        self.action(doc, ISSUE, self.manager)
        frappe.db.set_value("Letter Head", override.name, "content", "<p>Changed after issue</p>")
        pdf = PdfReader(BytesIO(certificate_pdf(doc.reload(), "https://example.test/verify")))
        text = "\n".join(page.extract_text() for page in pdf.pages)
        self.assertIn("Alternate issued heading", text)
        self.assertIn("Lab office", text)
        self.assertNotIn("Changed after issue", text)
        self.assertNotIn("Company default heading", text)

    def test_uploaded_letter_head_image_is_snapshotted_and_printed(self):
        from frappe.utils.file_manager import save_file
        from PIL import Image

        head = frappe.get_doc(doctype="Letter Head", letter_head_name=frappe.generate_hash(length=12)).insert()
        content = BytesIO()
        Image.new("RGB", (80, 20), "blue").save(content, format="PNG")
        image = save_file(f"{head.name}.png", content.getvalue(), head.doctype, head.name, is_private=0)
        head.image = image.file_url
        head.save()
        doc = self.issue(letter_head=head.name)
        self.assertTrue(doc.letter_head_image_snapshot)
        frappe.db.set_value("Letter Head", head.name, "image", None)
        pdf = PdfReader(BytesIO(certificate_pdf(doc.reload(), "https://example.test/verify")))
        self.assertTrue(pdf.pages[0].images)

    def test_company_header_footer_and_accreditation_space_are_printed_from_snapshots(self):
        from base64 import b64encode

        from frappe.utils.file_manager import save_file
        from PIL import Image

        head = BytesIO()
        Image.new("RGB", (84, 48), "blue").save(head, format="PNG")
        attachment = save_file(f"brand-{frappe.generate_hash(length=8)}.png", head.getvalue(), "Company", self.company)
        footer = BytesIO()
        Image.new("RGB", (280, 24), "green").save(footer, format="JPEG")
        footer_uri = "data:image/jpeg;base64," + b64encode(footer.getvalue()).decode("ascii")
        company_fields = {
            "custom_header_html": f'<div><img src="{attachment.file_url}"><p>Company letterhead</p></div>',
            "custom_footer_html": f'<img src="{footer_uri}"><p>Lab footer address</p><script>DO NOT PRINT</script>',
        }
        get_doc = frappe.get_doc

        def get_company_branding(*args, **kwargs):
            doc = get_doc(*args, **kwargs)
            if doc.doctype == "Company" and doc.name == self.company:
                doc.update(company_fields)
            return doc

        frappe.db.savepoint("brand_pdf")
        try:
            frappe.db.set_value("Calibration Device Type", self.device_type.name, "cc_number", "CC-TEST")
            with patch.object(frappe, "get_doc", side_effect=get_company_branding):
                doc = self.issue()
                self.assertTrue(doc.letter_head_image_snapshot)
                self.assertTrue(doc.letter_footer_image_snapshot)
                company_fields.update(custom_header_html="Changed header", custom_footer_html="Changed footer")
                pdf = PdfReader(BytesIO(certificate_pdf(doc.reload(), "https://example.test/verify")))
                self.assertEqual(len(pdf.pages), 3)
                for page in pdf.pages:
                    text = " ".join(page.extract_text().split())
                    for value in ("Company letterhead", "Lab footer address", "NABL logo space", "CC-TEST"):
                        self.assertIn(value, text)
                    for value in ("DO NOT PRINT", "Changed header", "Changed footer", "Issuer Address at Issue"):
                        self.assertNotIn(value, text)
                    self.assertGreaterEqual(len(page.images), 2)
        finally:
            frappe.db.rollback(save_point="brand_pdf")

    def test_device_type_accreditation_logo_is_snapshotted_only_for_new_issues(self):
        from frappe.utils.file_manager import save_file
        from PIL import Image
        from reportlab.pdfgen.canvas import Canvas

        from osduo_calibration.pdf import WIDTH

        content = BytesIO()
        Image.new("RGB", (85, 85), "black").save(content, format="PNG")
        device = frappe.get_doc("Calibration Device Type", self.device_type.name)
        attachment = save_file(f"emblem-{frappe.generate_hash(length=8)}.png", content.getvalue(),
                               device.doctype, device.name, is_private=1)
        frappe.db.savepoint("device_logo")
        try:
            device.nabl_logo = attachment.file_url
            device.ulr_number, device.ulr_valid_till = "ULR-LOGO-TEST", nowdate()
            with self.assertRaisesRegex(frappe.ValidationError, "Set the CC Number"):
                device.save()
            device.reload()
            device.cc_number = "CC-1234"
            device.ulr_number, device.ulr_valid_till = "ULR-LOGO-TEST", nowdate()
            device.nabl_logo = attachment.file_url
            device.save()
            doc = self.issue()
            self.assertTrue(doc.nabl_logo_snapshot)
            frappe.db.set_value(device.doctype, device.name, "nabl_logo", None)
            url = "https://example.test/verify"
            with (
                patch.object(Canvas, "drawImage", autospec=True, side_effect=Canvas.drawImage) as draw_image,
                patch.object(Canvas, "drawCentredString", autospec=True, side_effect=Canvas.drawCentredString) as centered,
                patch.object(Canvas, "drawRightString", autospec=True, side_effect=Canvas.drawRightString) as right,
            ):
                pdf = PdfReader(BytesIO(certificate_pdf(doc.reload(), url)))
            logos = draw_image.call_args_list
            cc_numbers = [args for args, _ in centered.call_args_list if args[3] == doc.cc_number]
            cert_numbers = [args for args, _ in right.call_args_list
                            if args[3] == f"Certificate No. {doc.certificate_number}"]
            self.assertEqual(len(logos), len(cc_numbers))
            self.assertEqual(len(cert_numbers), len(pdf.pages))
            for logo, cc, cert in zip(logos, cc_numbers, cert_numbers):
                _, _, x, y = logo.args
                self.assertAlmostEqual(cc[1], x + logo.kwargs["width"] / 2)
                self.assertLess(cc[2], y)
                self.assertAlmostEqual(cert[1], (float(pdf.pages[0].mediabox.width) + WIDTH) / 2, places=3)
                self.assertLess(cert[2], cc[2])
            for page in pdf.pages:
                self.assertEqual(len(page.images), 1)
                self.assertIn("CC-1234", page.extract_text())
                self.assertIn("ULR-LOGO-TEST", page.extract_text())
                self.assertNotIn("NABL logo space", page.extract_text())

            # A historical certificate without the new branding snapshot has
            # no uploaded logo or placeholder, even with a recorded CC Number.
            doc.branding_v2 = 0
            doc.nabl_logo_snapshot = None
            archived = PdfReader(BytesIO(certificate_pdf(doc, url)))
            self.assertFalse(archived.pages[0].images)
            self.assertNotIn("NABL logo space", archived.pages[0].extract_text())
        finally:
            frappe.db.rollback(save_point="device_logo")

    def test_customer_address_prints_in_three_lines_from_issued_snapshot(self):
        address = self.make_address(self.customer, "Customer", "201 Sample Road")
        frappe.db.set_value("Address", address, {
            "address_line2": "Building B", "pincode": "411003", "county": "Pune District", "state": "Maharashtra",
        })
        doc = self.issue(address=address)
        lines = ["201 Sample Road", "Building B", "Pune - 411003, Pune District, Maharashtra, India"]
        self.assertEqual(doc.reload().customer_address.splitlines(), lines)
        frappe.db.set_value("Address", address, "address_line1", "Changed after issue")
        url = "https://example.test/verify"
        text = PdfReader(BytesIO(certificate_pdf(doc, url))).pages[0].extract_text()
        self.assertIn("\n".join(lines), text)
        self.assertNotIn("Changed after issue", text)

        doc.customer_address = "201 Sample Road\nBuilding B\nPune\nMaharashtra\n411003\nIndia"
        legacy = PdfReader(BytesIO(certificate_pdf(doc, url))).pages[0].extract_text()
        self.assertIn("201 Sample Road\nBuilding B\nPune, Maharashtra, 411003, India", legacy)

    def test_axis_nominal_size_and_self_error_cannot_be_edited(self):
        frappe.set_user(self.engineer)
        doc = self.make_certificate().insert()
        for field, value in (("nominal_mm", "20"), ("self_error_length", "0.01")):
            doc.reload().readings[0].set(field, value)
            with self.assertRaisesRegex(frappe.ValidationError, "are read-only"):
                doc.save()
        doc.reload().readings[0].series_1 = "10.002"
        doc.save()
        self.assertEqual(doc.reload().readings[0].series_1, "10.002")

    def test_new_axis_reading_cannot_override_populated_master_values(self):
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12), unit_system="Metric",
            certificate_number="LOCKED-READING", calibration_date=nowdate(), next_due_date=nowdate(),
            readings=[dict(nominal_size="10", self_error="-0.001")],
        ).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        draft.results[0].calibration_master = master.name
        with self.assertRaisesRegex(frappe.ValidationError, "from the selected Calibration Master"):
            draft.insert()
        draft.readings[0].self_error_length = "-0.001"
        draft.insert()
        self.assertEqual(draft.reload().readings[0].self_error_length, "-0.001")

    def test_axis_tables_accept_multiple_points_and_group_combinations(self):
        base = self.make_certificate()
        height = base.results[0].as_dict()
        height["mpe_base_um"] = "2"
        reading = base.readings[0].as_dict()
        for values in (height, reading):
            values.pop("name", None)
            values.pop("idx", None)
        frontal = {**height, "measurement_group": "Frontal Squareness"}
        square_reading = {**reading, "series_1": "0.0035", "series_2": None, "series_3": None}
        doc = self.issue(
            measuring_axes=2, results=[height, frontal],
            readings=[reading, {**reading, "nominal_mm": "20", "series_1": "20.002",
                                "series_2": "20.002", "series_3": "20.002"}],
            axis_2_readings=[square_reading, {**square_reading, "nominal_mm": "20", "series_1": "0.004"}],
        )
        self.assertEqual([row.axis_number for row in doc.results], [1, 2])
        self.assertEqual([row.span_um for row in doc.results], [1, 0.5])
        self.assertEqual([row.deviation_um for row in doc.axis_2_readings], [3.5, 4])
        self.assertFalse(any(row.measurement_group for row in doc.readings + doc.axis_2_readings))
        pdf = PdfReader(BytesIO(certificate_pdf(doc, "https://example.test/verify")))
        self.assertIn("FREEDOM FROM BIAS · AXIS 1 · HEIGHT", pdf.pages[2].extract_text())
        self.assertIn("FREEDOM FROM BIAS · AXIS 2 · FRONTAL SQUARENESS", pdf.pages[3].extract_text())

        single = self.issue(results=[frontal], readings=[square_reading])
        self.assertEqual(single.readings[0].deviation_um, 3.5)

    def test_explicit_axis_numbers_and_mixed_units(self):
        quality = dict(mpe_base_um="20", uncertainty_um="1", coverage_factor="2", confidence_percent="95",
                       calibration_master=self.master)

        def reading(nominal, value, correction="0"):
            return dict(nominal_mm=nominal, self_error_length=correction,
                        series_1=value, series_2=value, series_3=value)

        doc = self.issue(
            measuring_axes=2,
            results=[
                dict(axis_number=2, measurement_group="Height", unit_system="Metric", measuring_range="400",
                     calibration_range="50–400", least_count="0.0001", thermal_expansion="1.2 + L / 300", **quality),
                dict(axis_number=1, measurement_group="X Axis", unit_system="Inches", measuring_range="0–20 in",
                     calibration_range="10", least_count="0.00001 in", thermal_expansion="11.5\nµm/m/°C", **quality),
            ],
            readings=[reading("1", "1.000004", "0.000001"), reading("2", "2.000008", "0.000000996")],
            axis_2_readings=[{**reading("10", "10.003"), "combination": "4 + 6"}],
        )
        by_axis = {row.axis_number: row for row in doc.results}
        self.assertEqual((by_axis[1].minimum_um, by_axis[1].maximum_um, by_axis[1].span_um), (3, 7.004, 4.004))
        self.assertEqual(by_axis[2].maximum_um, 3)
        self.assertEqual((by_axis[1].uncertainty_um, by_axis[2].uncertainty_um), ("1.25", "1"))
        self.assertEqual(doc.readings[0].average_mm, 1.000004)
        pdf = PdfReader(BytesIO(certificate_pdf(doc, "https://example.test/verify")))
        text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
        self.assertIn("11.5 µm/m/°C", [" ".join(line.split()) for line in pdf.pages[2].extract_text().splitlines()])
        self.assertIn("Deviation (µin)", pdf.pages[2].extract_text())
        for label in ("Series 3 (in)", "Series 3 (mm)", "3.00 µin", "4.00 µin", "3.00 µm", "1.00000", self.standard,
                      "±1.25 µin", "±1 µm",
                      "Calibration Master", self.procedure.procedure_name, self.method_standard.standard_name,
                      "Axis Measuring Range 0–20 in", "Axis Least Count 0.00001 in", "Calibration Range 10 in",
                      "Axis Measuring Range 400 mm", "Calibration Range 50–400 mm", "Axis Least Count 0.0001 mm",
                      "Axis Thermal Expansion Coefficient 1.2 + L / 300", "Combination", "4 + 6"):
            self.assertIn(label, text)
        for invalid in ("0–20 in in", "0.00001 in in", "1.2 + L / 300 mm", "Slip Combi"):
            self.assertNotIn(invalid, text)
        self.assertNotIn("4.004 µin", text)
        doc.error_display_precision_v2 = 0  # Simulate a previously issued mixed-unit certificate.
        self.assertIn("4.004 µin", PdfReader(BytesIO(certificate_pdf(doc, "https://example.test/verify")))
                      .pages[1].extract_text())

    def test_reference_layout_is_the_standard_certificate_pdf(self):
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Only issued certificates"):
            download_pdf(draft.name, kind="certificate-reference")
        self.action(draft, SEND, self.engineer)
        doc = self.action(draft, ISSUE, self.manager)

        url = "https://example.test/verify"
        reference = PdfReader(BytesIO(certificate_pdf(doc, url)))
        self.assertEqual(len(reference.pages), 3)
        self.assertAlmostEqual(float(reference.pages[0].mediabox.width), 210 * 72 / 25.4, places=3)
        for number, page in enumerate(reference.pages, 1):
            self.assertNotIn("REFERENCE FORMAT PREVIEW", page.extract_text())
            self.assertIn(f"Page {number} of 3", page.extract_text())
        reference_text = " ".join(" ".join(page.extract_text().split()) for page in reference.pages)
        self.assertIn("FEATURES OF THE CALIBRATED INSTRUMENT", reference_text)
        self.assertIn("FREEDOM FROM BIAS · AXIS 1 · HEIGHT", reference_text)
        for value in (doc.certificate_number, doc.customer_name, doc.results[0].master_certificate_no_snapshot,
                      "1.00", "Combination"):
            self.assertIn(value, reference_text)

        with patch("osduo_calibration.pdf_reference.qr_widget", wraps=qr_widget) as qr:
            download_pdf(doc.name, kind="certificate-reference")
        self.assertEqual(frappe.local.response.filename, f"{doc.certificate_number}-certificate.pdf")
        self.assertIn(doc.verification_token, qr.call_args.args[0])
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            download_pdf(doc.name, kind="certificate-reference")

    def test_company_print_formats_route_independent_downloads(self):
        from osduo_calibration.print_formats import FORMATS, calibration_print_data

        doc = self.issue()
        self.assertTrue(calibration_print_data(doc.name)["axes"][0]["chart"].startswith("data:image/svg+xml;base64,"))
        certificate_field, _, starter, _ = FORMATS["certificate"]
        sticker_field, _, sticker, _ = FORMATS["sticker"]
        self.addCleanup(frappe.db.set_value, "Company", self.company, {certificate_field: None, sticker_field: None})

        frappe.set_user("Administrator")
        editable = frappe.copy_doc(frappe.get_doc("Print Format", starter))
        editable.name = "Calibration Test Layout " + frappe.generate_hash(length=8)
        editable.standard = "No"
        editable.html = editable.html.replace("<h1>Calibration Certificate</h1>", "<h1>Custom A4 Certificate</h1>")
        editable.insert()
        company = frappe.get_doc("Company", self.company)
        company.set(certificate_field, editable.name)
        company.save()

        frappe.set_user(self.manager)
        download_pdf(doc.name, "certificate-reference")
        certificate = PdfReader(BytesIO(frappe.local.response.filecontent))
        cover = " ".join(normalize("NFKC", certificate.pages[0].extract_text()).split())
        self.assertIn("Custom A4 Certificate", cover)
        self.assertIn(doc.certificate_number, cover)
        self.assertAlmostEqual(float(certificate.pages[0].mediabox.width), 210 * 72 / 25.4, delta=1)
        text = " ".join(normalize("NFKC", page.extract_text()) for page in certificate.pages)
        text = " ".join(text.split())
        self.assertIn("Maximum Error Measured", text)
        self.assertIn("Nominal Size (mm)", text)
        self.assertIn(doc.results[0].master_certificate_no_snapshot, text.replace("- ", "-"))
        links = [ref.get_object().get("/A", {}).get("/URI") for ref in certificate.pages[0].get("/Annots", [])]
        self.assertTrue(any(doc.verification_token in (url or "") for url in links), links)

        with patch("osduo_calibration.api.sticker_pdf", wraps=sticker_pdf) as fallback:
            download_pdf(doc.name, "sticker")
            fallback.assert_called_once()

        frappe.set_user("Administrator")
        company.reload().set(sticker_field, sticker)
        company.save()
        frappe.set_user(self.manager)
        download_pdf(doc.name, "sticker")
        label = PdfReader(BytesIO(frappe.local.response.filecontent))
        self.assertEqual(len(label.pages), 1, [page.extract_text() for page in label.pages])
        self.assertAlmostEqual(float(label.pages[0].mediabox.width), 87 * 72 / 25.4, delta=1)
        self.assertAlmostEqual(float(label.pages[0].mediabox.height), 46 * 72 / 25.4, delta=1)
        self.assertIn(doc.certificate_number, label.pages[0].extract_text())
        links = [ref.get_object().get("/A", {}).get("/URI") for ref in label.pages[0].get("/Annots", [])]
        self.assertTrue(any(doc.verification_token in (url or "") for url in links), links)

        frappe.db.set_value("Print Format", editable.name, "disabled", 1)
        with self.assertRaisesRegex(frappe.ValidationError, "enabled Calibration Certificate"):
            download_pdf(doc.name)
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        self.assertIsNone(calibration_print_data(draft.name))
        with self.assertRaisesRegex(frappe.ValidationError, "Only issued"):
            download_pdf(draft.name, "sticker")

    def test_sample_readings_and_axis_reference(self):
        def reading(slip, error, series):
            return dict(nominal_mm=slip, self_error_length=error,
                        series_1=series[0], series_2=series[1], series_3=series[2])

        rows = [
            reading("300", "-0.0050", ["299.9990", "299.9990", "299.9990"]),
            reading("300", "0.0050", ["300.0060", "300.0060", "300.0060"]),
            reading("300", "0.0050", ["300.0010", "300.0010", "300.0010"]),
            reading("300", "0.0050", ["299.9990", "300.0010", "300.0010"]),
        ]
        frappe.set_user(self.engineer)
        draft = self.make_certificate(readings=rows)
        draft.results[0].calibration_master = None
        draft.insert()
        self.assertEqual([f"{row.average_mm:.4f}" for row in draft.readings],
                         ["299.9990", "300.0060", "300.0010", "300.0003"])
        self.assertEqual([f"{row.deviation_length:.4f}" for row in draft.readings],
                         ["0.0040", "0.0010", "-0.0040", "-0.0047"])
        summary = draft.results[0]
        self.assertEqual((summary.minimum_um, summary.maximum_um, summary.span_um), (-4.67, 4, 8.67))
        with self.assertRaisesRegex(frappe.ValidationError, "Calibration Master for Axis 1"):
            self.action(draft, SEND, self.engineer)
        draft.reload().results[0].calibration_master = self.master
        draft.save()
        self.action(draft, SEND, self.engineer)
        self.action(draft, ISSUE, self.manager)
        self.assertEqual(draft.results[0].reference_standard_name, self.standard)
        self.assertFalse(draft.traceability)
        pdf = PdfReader(BytesIO(certificate_pdf(draft, "https://example.test/verify")))
        self.assertIn("-4.67", pdf.pages[2].extract_text())

    def test_master_values_units_and_issued_catalog_snapshots(self):
        frappe.set_user(self.manager)
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=f"Metric master {frappe.generate_hash(length=6)}",
            unit_system="Metric", readings=[{"nominal_size": "10", "self_error": "-0.00012345678901"}],
            serial_number="MASTER-SERIAL-TRACE", certificate_number="MASTER-CERT-TRACE",
            calibration_date=add_days(nowdate(), -1), next_due_date=add_days(nowdate(), 30),
        ).insert()
        self.assertEqual(master.reload().readings[0].self_error, "-0.00012345678901")
        master.readings[0].nominal_size = "-10"
        with self.assertRaisesRegex(frappe.ValidationError, "Nominal size must be zero or greater"):
            master.save()

        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        draft.results[0].calibration_master = master.name
        draft.device_model = self.make_model([
            dict(measurement_group_link="Height", unit_system="Inches", measuring_range="1 in"),
        ]).name
        original_instrument = draft.customer_instrument
        draft.customer_instrument = self.make_instrument(device_model=draft.device_model).name
        with self.assertRaisesRegex(frappe.ValidationError, "must use the same unit system"):
            draft.insert()
        draft.device_model = self.device_model.name
        draft.customer_instrument = original_instrument
        draft.readings[0].self_error_length = master.reload().readings[0].self_error
        draft.insert()
        self.action(draft, SEND, self.engineer)
        self.action(draft, ISSUE, self.manager)
        previous = (master.master_name, self.procedure.procedure_name, self.method_standard.standard_name)
        self.assertEqual(draft.results[0].master_certificate_no_snapshot, "MASTER-CERT-TRACE")
        self.assertEqual(draft.results[0].master_serial_no_snapshot, "MASTER-SERIAL-TRACE")
        self.assertEqual(getdate(draft.results[0].master_calibration_date_snapshot), getdate(master.calibration_date))
        self.assertEqual(getdate(draft.results[0].master_next_due_date_snapshot), getdate(master.next_due_date))
        frappe.db.set_value(master.doctype, master.name, {"certificate_number": "RENEWED-MASTER-CERT",
                                                         "next_due_date": add_days(nowdate(), 60)})

        for catalog, field in ((master, "master_name"), (self.procedure, "procedure_name"),
                               (self.method_standard, "standard_name")):
            frappe.db.set_value(catalog.doctype, catalog.name, field, frappe.generate_hash(length=12))
        draft.reload()
        pdf = PdfReader(BytesIO(certificate_pdf(draft, "https://example.test/verify")))
        text = "\n".join(page.extract_text() for page in pdf.pages)
        for label in (*previous, "MASTER-CERT-TRACE", "MASTER-SERIAL-TRACE"):
            self.assertIn(label, text)
        self.assertNotIn("RENEWED-MASTER-CERT", text)
        self.assertEqual(draft.readings[0].self_error_length, "-0.00012345678901")

    def test_catalogs_use_distinct_default_naming_series(self):
        for doctype in (
            "Calibration Certificate", "Calibration Instrument", "Calibration Device Type",
            "Calibration Device Model", "Calibration Discipline", "Calibration Device Category",
            "Calibration Master", "Calibration Procedure", "Reference Standard",
        ):
            self.assertEqual(frappe.get_meta(doctype).fields[0].fieldname, "naming_series", doctype)
        for name, prefix in (
            (self.device_type.name, "CAL-DVT-"), (self.device_model.name, "CAL-MDL-"),
            (self.discipline.name, "CAL-DIS-"), (self.category.name, "CAL-CAT-"),
            (self.master, "CAL-MST-"), (self.procedure.name, "CAL-PRC-"),
            (self.method_standard.name, "CAL-STD-"),
        ):
            self.assertRegex(name, rf"^{prefix}\d{{5,}}$")
        master = frappe.get_doc("Calibration Master", self.master)
        next_master = frappe.get_doc(doctype=master.doctype, master_name=frappe.generate_hash(length=12)).insert()
        self.assertGreater(int(next_master.name.rsplit("-", 1)[1]), int(master.name.rsplit("-", 1)[1]))

    def test_existing_master_combinations_are_only_available_to_legacy_certificates(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings

        frappe.set_user(self.manager)
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12), unit_system="Metric",
            certificate_number="COMBINATIONS", calibration_date=add_days(nowdate(), -1), next_due_date=nowdate(),
            readings=[
                dict(nominal_size="50.0", self_error="-0.00000000000003"),
                dict(nominal_size="100", self_error="0.00000000000005"),
                dict(nominal_size="200", self_error="-0.001"),
                dict(nominal_size="500", self_error="0.0002"),
            ],
        ).insert()
        master.db_set("legacy_combinations", '[["50", "100"], ["50", "200", "500"]]')
        master.reload().readings[1].self_error = "0.002"
        master.save().reload()
        frappe.set_user(self.engineer)
        self.assertEqual([row["nominal_mm"] for row in get_axis_readings(master.name, "Metric")["readings"]],
                         ["50", "100", "200", "500"])
        template = get_axis_readings(master.name, "Metric", include_legacy=True)
        self.assertEqual(template["certificate_number"], "COMBINATIONS")
        self.assertEqual(template["readings"][4], dict(
            nominal_mm="150", self_error_length="0.00199999999997", combination="50 + 100",
            source_calibration_master=master.name,
        ))
        with self.assertRaisesRegex(frappe.ValidationError, "same unit system"):
            get_axis_readings(master.name, "Inches")
        frappe.set_user(self.sales_user)
        with self.assertRaises(frappe.PermissionError):
            get_axis_readings(master.name, "Metric")

    def test_master_rejects_duplicate_nominals(self):
        with self.assertRaisesRegex(frappe.ValidationError, "Nominal size 50 is duplicated"):
            frappe.get_doc(
                doctype="Calibration Master", master_name=frappe.generate_hash(length=12), unit_system="Metric",
                readings=[{"nominal_size": size, "self_error": "0"} for size in ("50", "050.00")],
            ).insert()

    def test_model_nominal_plan_requires_points_and_keeps_existing_draft_readings(self):
        frappe.set_user(self.engineer)
        existing = self.make_certificate().insert()
        self.legacy_fixture.stop()
        self.assertFalse(existing.reload().nominal_plan)
        self.action(existing, SEND, self.engineer)
        self.assertEqual(self.action(existing, ISSUE, self.manager).readings[0].nominal_mm, "10")
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "Set nominal sizes on the Device Model"):
            self.make_certificate(readings=[]).insert()

    def test_model_nominal_sizes_and_cross_master_combinations_on_six_axes(self):
        from osduo_calibration.nominal_sources import (
            preview_nominal_source, preview_nominal_sources, suggest_nominal_stacks, suggest_nominal_stacks_batch,
        )

        self.legacy_fixture.stop()
        axes = [{"measurement_group_link": "Height", "measuring_range": "0–200 mm",
                 "unit_system": "Metric", "mpe_base_um": "3"}] * 6
        plan = {f"axis_{axis}_nominal_sizes": [{"nominal_size": "50"}] for axis in range(1, 7)}
        plan["axis_6_nominal_sizes"].extend([{"nominal_size": "150"}, {"nominal_size": "200"}])
        model = self.make_model(axes, **plan)

        def make_master(code, rows):
            return frappe.get_doc(
                doctype="Calibration Master", master_name=frappe.generate_hash(length=12), unit_system="Metric",
                certificate_number=code, calibration_date=add_days(nowdate(), -1), next_due_date=add_days(nowdate(), 10),
                readings=[{"nominal_size": size, "self_error": error} for size, error in rows],
            ).insert()

        first = make_master("PRIMARY", [("50", "-0.0011"), ("150", "0.0050")])
        second = make_master("ADDITIONAL", [("100", "0.0023"), ("50", "0.003")])

        def reading(nominal, *parts):
            sources = json.dumps([[master.name, size, master.certificate_number, str(master.calibration_date)]
                                  for master, size in parts])
            return {**preview_nominal_source(nominal, sources, "Metric"),
                    "master_components": sources, "series_1": nominal}

        exact = reading("50.000001", (first, "50"))
        combined = reading("150", (first, "50"), (second, "100"))
        same_master = reading("200", (first, "50"), (first, "150"))
        self.assertEqual(combined["combination"], f"{first.name}: 50 + {second.name}: 100")
        self.assertEqual(combined["self_error_length"], "0.0012")
        self.assertEqual(suggest_nominal_stacks("700", '["200", "500", "300", "400", "25", "75"]'),
                         [[0, 1], [2, 3]])
        self.assertEqual(suggest_nominal_stacks("275", '["25", "50", "200"]'), [[0, 1, 2]])
        # Equal sizes from different Masters retain their checkbox positions.
        stacks = suggest_nominal_stacks_batch('["100", "150", "225"]', '["50", "100", "50"]')
        self.assertEqual(stacks, [[[0, 2]], [[0, 1], [1, 2]], []])
        same_size = reading("100", (first, "50"), (second, "50"))
        previews = preview_nominal_sources(json.dumps([
            ["100", same_size["master_components"]], ["150", combined["master_components"]],
        ]), "Metric")
        self.assertEqual([row["self_error_length"] for row in previews], ["0.0019", "0.0012"])
        self.assertIn(f"{first.name}: 50", previews[0]["combination"])
        self.assertIn(f"{second.name}: 50", previews[0]["combination"])
        stale = json.loads(combined["master_components"])
        stale[1][2] = "OLD-REVISION"
        with self.assertRaisesRegex(frappe.ValidationError, "revision changed"):
            preview_nominal_sources(json.dumps([
                ["100", same_size["master_components"]], ["150", json.dumps(stale)],
            ]), "Metric")
        with self.assertRaisesRegex(frappe.ValidationError, "must total"):
            reading("175", (first, "50"), (second, "100"))
        with self.assertRaisesRegex(frappe.ValidationError, "only once"):
            reading("100", (first, "50"), (first, "050.0"))

        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        draft = self.make_certificate(
            device_model=model.name, customer_instrument=instrument.name,
            results=[{"axis_number": axis, "coverage_factor": "2", "confidence_percent": "95",
                      "calibration_master": first.name} for axis in range(1, 7)],
            additional_masters=[{"axis_number": 6, "calibration_master": second.name}],
            **{field: [{**exact, "nominal_mm": "50"}] for field in READINGS_BY_AXIS.values()},
        ).insert()
        self.assertEqual([row.nominal_mm for row in draft.axis_6_readings], ["50", "150", "200"])
        self.assertEqual(draft.axis_6_readings[1].self_error_length, "0.005")
        self.assertFalse(draft.axis_6_readings[2].self_error_length)
        with self.assertRaisesRegex(frappe.ValidationError, "missing Model nominal sizes: 200"):
            self.action(draft, SEND, self.engineer)
        draft.reload()
        draft.axis_6_readings[1].update({**combined, "self_error_length": "0"})
        with self.assertRaisesRegex(frappe.ValidationError, "self error changed or does not match"):
            draft.save()
        draft.reload().axis_6_readings[1].update(combined)
        draft.axis_6_readings[2].update(same_master)
        draft.save()
        draft.set("additional_masters", [])
        with self.assertRaisesRegex(frappe.ValidationError, "Assign every selected Calibration Master"):
            draft.save()
        draft.reload()
        self.action(draft, SEND, self.engineer)
        issued = self.action(draft, ISSUE, self.manager)
        self.assertEqual(issued.axis_6_readings[1].deviation_um, -1.2)
        self.assertEqual(issued.additional_masters[0].master_certificate_no_snapshot, "ADDITIONAL")
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        self.assertIn(f"{second.name}: 100", " ".join(pdf.pages[-1].extract_text().split()))

    def test_repeatability_snapshot_approval_and_pdf_per_axis(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings
        from osduo_calibration.device_catalog import get_certificate_model_setup
        from osduo_calibration.nominal_sources import preview_nominal_source
        from osduo_calibration.pdf import repeatability_chart_data, repeatability_report_data

        self.legacy_fixture.stop()
        axes = [
            {"measurement_group_link": "Height", "measuring_range": "0–200 mm",
             "unit_system": "Metric", "mpe_base_um": "5"},
            {"measurement_group_link": "X Axis", "measuring_range": "0–2 in", "unit_system": "Inches"},
        ]

        def point(nominal, limit):
            return {"nominal_size": nominal, "repeatability": 1, "repeatability_count": 3, "repeatability_rmpe": limit}

        model = self.make_model(axes, axis_1_nominal_sizes=[point("50", "4"), point("100", "6")],
                                axis_2_nominal_sizes=[point("1", "2")])

        def master(unit, sizes_and_errors, serial):
            return frappe.get_doc(
                doctype="Calibration Master", master_name=frappe.generate_hash(length=12), serial_number=serial,
                unit_system=unit, certificate_number=serial, calibration_date=add_days(nowdate(), -1),
                next_due_date=add_days(nowdate(), 30),
                readings=[{"nominal_size": size, "self_error": error} for size, error in sizes_and_errors],
            ).insert()

        primary = master("Metric", [("40", "0.002"), ("50", "-0.001"), ("100", "0")], "METRIC-SERIAL")
        extra = master("Metric", [("60", "-0.001")], "SLIP-SERIAL")
        inches = master("Inches", [("1", "0.000002")], "INCH-SERIAL")
        self.assertEqual(get_axis_readings(primary.name, "Metric")["serial_number"], "METRIC-SERIAL")
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        draft = self.make_certificate(
            device_model=model.name, customer_instrument=instrument.name, readings=[],
            results=[{"axis_number": axis, "coverage_factor": "2", "confidence_percent": "95",
                      "calibration_master": reference.name}
                     for axis, reference in enumerate((primary, inches), 1)],
            additional_masters=[{"axis_number": 1, "calibration_master": extra.name}],
        ).insert()
        self.assertEqual([row.unit for row in draft.repeatability_readings], ["mm"] * 6 + ["in"] * 3)
        stack = json.dumps([
            [reference.name, nominal, reference.certificate_number, str(reference.calibration_date)]
            for reference, nominal in ((primary, "40"), (extra, "60"))
        ])
        draft.readings[0].series_1 = "49.999"
        draft.readings[1].update({**preview_nominal_source("100", stack, "Metric"), "master_components": stack,
                                  "series_1": "100.001"})
        draft.axis_2_readings[0].series_1 = "1.000002"
        deleted = draft.repeatability_readings[0]
        deleted.measured_value = "50"
        draft.save()
        draft.remove(deleted)
        draft.save()
        replacement = draft.reload().repeatability_readings[0]
        self.assertNotEqual(replacement.name, deleted.name)
        self.assertEqual((replacement.axis_number, replacement.nominal_size, replacement.sequence), (1, "50", 1))
        self.assertFalse(replacement.measured_value)
        with self.assertRaisesRegex(frappe.ValidationError, "nominal position 50: enter repeatability reading 1"):
            self.action(draft, SEND, self.engineer)
        draft.reload()
        frappe.set_user("Administrator")
        model.reload().axis_1_nominal_sizes[0].repeatability_rmpe = "99"
        for row in model.axis_1_nominal_sizes + model.axis_2_nominal_sizes:
            row.repeatability_use_range = 1
        model.save()
        range_plan = get_certificate_model_setup(model.name)["repeatability"]
        self.assertTrue(all(point["method"] == "range" for points in range_plan.values() for point in points))
        frappe.set_user(self.engineer)
        raw_values = ["50", "50", "50.003", "100", "100", "100", "1", "1", "1.000003"]
        for row, value in zip(draft.repeatability_readings, raw_values):
            row.measured_value = value
        draft.repeatability_plan = json.dumps(range_plan)  # Desk cannot override the saved method or limit.
        draft.save()
        self.action(draft, SEND, self.engineer)
        issued = self.action(draft, ISSUE, self.manager)
        metric_study = repeatability_report_data(issued, issued.results[0])
        self.assertEqual(metric_study["measurement_tables"], [{
            "headers": ["No.", "Nominal Position", "Reading 1", "Reading 2", "Reading 3", "RMPE"],
            "rows": [[1, "49.999", "50", "50", "50.003", "4.00"], [2, "100.001", "100", "100", "100", "6.00"]],
        }])
        self.assertEqual(metric_study["summary_headers"],
                         ["Position (mm)", "Readings", "Repeatability R (2s) (µm)", "RMPE (µm)"])
        self.assertEqual(metric_study["summary_rows"],
                         [["49.999", 3, "3.46", "4.00"], ["100.001", 3, "0.00", "6.00"]])
        self.assertEqual(repeatability_report_data(issued, issued.results[1])["summary_rows"],
                         [["1.000002", 3, "3.46", "2.00"]])
        self.assertEqual(issued.results[0].span_um, 0)
        self.assertEqual(issued.results[0].mpe_base_um, "5")
        unit, traces, mixed = repeatability_chart_data(issued, issued.results)
        self.assertEqual((unit, mixed), ("µm", True))
        self.assertEqual([(trace["axis"], trace["position"]) for trace in traces],
                         [(1, "49.999 mm"), (1, "100.001 mm"), (2, "1.000002 in")])
        self.assertEqual(traces[0]["values"], [-1.0, -1.0, 2.0])
        self.assertEqual(traces[1]["values"], [0.0, 0.0, 0.0])
        self.assertEqual(traces[2]["values"], [-0.0254, -0.0254, 0.0508])
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        pages = [page.extract_text() for page in pdf.pages]
        studies = [page for page in pages if "REPEATABILITY STUDY" in page]
        self.assertEqual(len(studies), 2)
        self.assertIn("AXIS 1 - REPEATABILITY READINGS", studies[0])
        self.assertIn("50.003", studies[0])
        self.assertIn("AXIS 2 - REPEATABILITY READINGS", studies[1])
        self.assertIn("1.000003", studies[1])
        self.assertNotIn("freedom from bias", " ".join(studies).lower())
        charts = [page for page in pages if "REPEATABILITY CHART - ALL STUDIED AXES" in page]
        self.assertEqual(charts, studies[:1])
        self.assertLess(charts[0].index("REPEATABILITY MEASUREMENT SUMMARY"),
                        charts[0].index("REPEATABILITY CHART - ALL STUDIED AXES"))
        self.assertLess(charts[0].index("REPEATABILITY CHART - ALL STUDIED AXES"),
                        charts[0].index("AXIS 1 - REPEATABILITY READINGS"))
        self.assertLess(studies[1].index("REPEATABILITY MEASUREMENT SUMMARY"),
                        studies[1].index("AXIS 2 - REPEATABILITY READINGS"))
        self.assertIn("Axis 1 · Height · 49.999 mm", charts[0])
        self.assertIn("Axis 1 · Height · 100.001 mm", charts[0])
        self.assertIn("Axis 2 · X Axis · 1.000002 in", charts[0])
        self.assertNotIn("Range (Max − Min)", " ".join(studies))
        # Exercise the alternate snapshot without saving changes to the issued certificate.
        issued.repeatability_plan = json.dumps(range_plan)
        range_study = repeatability_report_data(issued, issued.results[0])
        self.assertEqual(range_study["summary_headers"],
                         ["Position (mm)", "Readings", "Range (Max − Min) (µm)", "RMPE (µm)"])
        self.assertEqual(range_study["summary_rows"][0], ["49.999", 3, "3.00", "99.00"])
        alternate = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        range_text = " ".join(page.extract_text() for page in alternate.pages)
        self.assertIn("Range (Max − Min)", range_text)
        self.assertNotIn("Repeatability R (2s)", range_text)

    def test_repeatability_pdf_wraps_long_reading_tables_without_mixing_positions(self):
        from osduo_calibration.pdf import repeatability_report_data

        positions = [{"nominal_size": "50", "count": 10, "rmpe": "3"},
                     {"nominal_size": "100", "count": 3, "rmpe": "6"}]
        doc = frappe._dict(
            repeatability_plan=json.dumps({"1": positions}),
            readings=[frappe._dict(nominal_mm=point["nominal_size"], self_error_length="-0.001")
                      for point in positions],
            repeatability_readings=[
                frappe._dict(axis_number=1, nominal_size=point["nominal_size"], sequence=sequence,
                             measured_value=point["nominal_size"])
                for point in positions for sequence in range(1, point["count"] + 1)
            ],
        )
        # The correction belongs to squareness, not to the position's height.
        study = repeatability_report_data(doc, frappe._dict(axis_number=1, unit_system="Metric",
                                                            calculation_method="Squareness"))
        self.assertIn("Repeatability R (2s) (µm)", study["summary_headers"])  # Old snapshot without a method.
        self.assertEqual(len(study["measurement_tables"]), 2)
        first, second = study["measurement_tables"]
        self.assertEqual(first["headers"], ["No.", "Nominal Position", *[f"Reading {i}" for i in range(1, 7)], "RMPE"])
        self.assertEqual(second["headers"], ["No.", "Nominal Position", *[f"Reading {i}" for i in range(7, 11)], "RMPE"])
        self.assertEqual(second["rows"], [
            [1, "50", "50", "50", "50", "50", "3.00"], [2, "100", "", "", "", "", "6.00"],
        ])

    def test_model_repeatability_validates_count_limit_and_positions(self):
        axes = [{"measurement_group_link": "Height", "measuring_range": "0–200 mm", "unit_system": "Metric"}]
        positions = [{"nominal_size": str(size), "repeatability": 1, "repeatability_count": 3, "repeatability_rmpe": "2"}
                     for size in (25, 50, 75, 100)]
        for rows, message in (
            ([{**positions[0], "repeatability_count": 2}], "at least 3 readings"),
            ([{**positions[0], "repeatability_rmpe": "0"}], "MPE must be greater than zero"),
            (positions, "no more than 3 positions"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(frappe.ValidationError, message):
                self.make_model(axes, axis_1_nominal_sizes=rows)
        for tables in (
            {"axis_1_nominal_sizes": [positions[0], {**positions[1], "repeatability_use_range": 1}]},
            {"axis_1_nominal_sizes": [positions[0]], "axis_2_nominal_sizes": [{**positions[1], "repeatability_use_range": 1}]},
        ):
            with self.subTest(axes=len(tables)), self.assertRaisesRegex(frappe.ValidationError, "same repeatability method"):
                self.make_model(axes * len(tables), **tables)

    def test_master_unit_cannot_reinterpret_saved_values_and_populated_master_needs_units(self):
        frappe.set_user(self.manager)
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=f"Gauge {frappe.generate_hash(length=8)}", unit_system="Metric",
            next_due_date=nowdate(),
            readings=[{"nominal_size": "100", "self_error": "-0.002"}],
        ).insert()
        master.unit_system = "Inches"
        with self.assertRaisesRegex(frappe.ValidationError, "Clear the saved master readings"):
            master.save()
        self.assertEqual(master.reload().unit_system, "Metric")

        # Simulate pre-existing bad master data; the certificate must reject it too.
        frappe.db.set_value(master.doctype, master.name, "unit_system", "")
        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        draft.results[0].calibration_master = master.name
        with self.assertRaisesRegex(frappe.ValidationError, "has readings but no valid unit system"):
            draft.insert()

        frappe.set_user(self.manager)
        master.reload().set("readings", [])
        master.unit_system = "Inches"
        master.save()
        self.assertEqual(master.reload().unit_system, "Inches")

    def test_master_validity_gates_both_approval_steps_and_includes_due_date(self):
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        today = getdate()
        for values, message in (
            ({"certificate_number": ""}, "requires Certificate Number"),
            ({"certificate_number": "TRACE-VALID", "calibration_date": add_days(today, 1),
              "next_due_date": add_days(today, 10)}, "must be valid on the certificate Calibration Date"),
            ({"calibration_date": add_days(today, -10), "next_due_date": add_days(today, -1)},
             "must be valid on the certificate Calibration Date"),
        ):
            frappe.db.set_value("Calibration Master", self.master, values)
            with self.assertRaisesRegex(frappe.ValidationError, message):
                self.action(draft.reload(), SEND, self.engineer)
        frappe.db.set_value("Calibration Master", self.master, {"calibration_date": today, "next_due_date": today})
        self.action(draft.reload(), SEND, self.engineer)
        self.assertFalse(draft.results[0].master_name_snapshot)
        frappe.db.set_value("Calibration Master", self.master, "next_due_date", None)
        with self.assertRaisesRegex(frappe.ValidationError, "requires Certificate Number"):
            self.action(draft.reload(), ISSUE, self.manager)
        frappe.db.set_value("Calibration Master", self.master, "next_due_date", today)
        self.action(draft.reload(), ISSUE, self.manager)
        self.assertEqual(getdate(draft.results[0].master_next_due_date_snapshot), today)

    def test_master_usability_uses_todays_date_even_when_work_was_valid(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings

        today = getdate()
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12), certificate_number="TEST-EXPIRY",
            calibration_date=add_days(today, -10), next_due_date=today,
        ).insert()
        self.assertEqual(master.reload().as_dict()["enabled_for_calibration"], 1)
        master.next_due_date = add_days(today, 1)
        self.assertEqual(master.enabled_for_calibration, 1)
        master.next_due_date = None
        self.assertEqual(master.enabled_for_calibration, 0)
        frappe.set_user(self.engineer)
        pending = self.make_certificate(calibration_date=add_days(today, -4))
        pending.results[0].calibration_master = master.name
        pending.insert()
        self.action(pending, SEND, self.engineer)
        frappe.db.set_value("Calibration Master", master.name, "next_due_date", add_days(today, -1))
        self.assertEqual(master.reload().as_dict()["enabled_for_calibration"], 0)
        with self.assertRaisesRegex(frappe.ValidationError, "Next Due Date must be today or later"):
            get_axis_readings(master.name, "Metric")
        expired_draft = self.make_certificate(calibration_date=add_days(today, -4))
        expired_draft.results[0].calibration_master = master.name
        with self.assertRaisesRegex(frappe.ValidationError, "Next Due Date must be today or later"):
            expired_draft.insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Next Due Date must be today or later"):
            self.action(pending, ISSUE, self.manager)

    def test_master_renewal_requires_reload_and_can_return_pending_to_draft(self):
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12),
            unit_system="Metric", certificate_number="ORIGINAL-REVISION",
            calibration_date=add_days(nowdate(), -365), next_due_date=add_days(nowdate(), 365),
            readings=[dict(nominal_size="10", self_error="0")],
        ).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        draft.results[0].calibration_master = master.name
        draft.readings[0].source_calibration_master = master.name
        draft.insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Clear and reload"):
            self.action(draft, SEND, self.engineer)
        draft.reload()
        new_reading = draft.readings[0].as_dict()
        for key in ("name", "parent", "parenttype", "parentfield"):
            new_reading.pop(key, None)
        draft.set("readings", [])
        draft.append("readings", new_reading)
        draft.results[0].loaded_master_cert_no = master.certificate_number
        draft.results[0].loaded_master_cal_date = master.calibration_date
        draft.save()
        frappe.db.set_value(master.doctype, master.name, "certificate_number", "RENEWED-TRACE")
        with self.assertRaisesRegex(frappe.ValidationError, "revision for Axis 1 has changed"):
            self.action(draft.reload(), SEND, self.engineer)
        frappe.db.set_value(master.doctype, master.name, "certificate_number", master.certificate_number)
        self.action(draft.reload(), SEND, self.engineer)
        frappe.db.set_value(master.doctype, master.name, "calibration_date", add_days(getdate(), -30))
        with self.assertRaisesRegex(frappe.ValidationError, "revision for Axis 1 has changed"):
            self.action(draft.reload(), ISSUE, self.manager)
        with self.assertRaises(WorkflowTransitionError):
            self.action(draft.reload(), RETURN, self.engineer)
        self.action(draft.reload(), RETURN, self.manager)
        self.assertEqual(draft.workflow_state, DRAFT)
        frappe.set_user(self.engineer)
        draft.set("readings", [])
        draft.append("readings", new_reading)
        draft.results[0].loaded_master_cal_date = add_days(getdate(), -30)
        draft.save()
        self.action(draft, SEND, self.engineer)
        self.action(draft, ISSUE, self.manager)

    def test_master_reading_changes_block_approval_without_revision_change(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings

        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12),
            unit_system="Metric", certificate_number="UNCHANGED-REVISION",
            calibration_date=add_days(nowdate(), -1), next_due_date=add_days(nowdate(), 30),
            readings=[dict(nominal_size="10", self_error="0.001")],
        ).insert()
        frappe.set_user(self.engineer)
        loaded = get_axis_readings(master.name, "Metric")
        draft = self.make_certificate(readings=[dict(loaded["readings"][0], series_1="10.002")])
        draft.results[0].update(dict(calibration_master=master.name,
                                     loaded_master_cert_no=loaded["certificate_number"],
                                     loaded_master_cal_date=loaded["calibration_date"]))
        draft.insert()

        frappe.set_user(self.manager)
        master.readings[0].self_error = "0.002"
        master.save()
        with self.assertRaisesRegex(frappe.ValidationError, "Clear and reload"):
            self.action(draft, SEND, self.engineer)
        self.assertEqual(draft.reload().workflow_state, DRAFT)

        frappe.set_user(self.manager)
        master.readings[0].self_error = "0.001"
        master.save()
        self.action(draft, SEND, self.engineer)
        frappe.set_user(self.manager)
        master.set("readings", [])
        master.save()
        with self.assertRaisesRegex(frappe.ValidationError, "Clear and reload"):
            self.action(draft, ISSUE, self.manager)
        self.assertEqual(draft.reload().workflow_state, PENDING)
        self.assertEqual(self.action(draft, RETURN, self.manager).workflow_state, DRAFT)

    def test_master_change_requires_clearing_saved_or_loaded_readings(self):
        other = frappe.get_doc(doctype="Calibration Master", master_name=frappe.generate_hash(length=12),
                               next_due_date=nowdate()).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        draft.readings[0].source_calibration_master = self.master
        draft.results[0].calibration_master = other.name
        with self.assertRaisesRegex(frappe.ValidationError, "loaded from another Calibration Master"):
            draft.insert()
        draft.results[0].calibration_master = self.master
        draft.insert()
        draft.results[0].calibration_master = other.name
        with self.assertRaisesRegex(frappe.ValidationError, "Clear the saved readings for Axis 1"):
            draft.save()
        draft.reload().results[0].calibration_master = other.name
        draft.set("readings", [])
        draft.save()
        self.assertEqual(draft.reload().results[0].calibration_master, other.name)

    def test_additional_masters_preserve_provenance_and_share_an_axis_summary(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings

        other = frappe.get_doc(
            doctype="Calibration Master", master_name="Additional master " + frappe.generate_hash(length=8),
            unit_system="Metric", certificate_number="ADDITIONAL-CERT",
            calibration_date=add_days(nowdate(), -2), next_due_date=add_days(nowdate(), 10),
            readings=[dict(nominal_size="10", self_error="0.002")],
        ).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate()
        template = get_axis_readings(other.name, "Metric")
        draft.append("additional_masters", dict(axis_number=1, calibration_master=other.name,
                                                loaded_master_cert_no=template["certificate_number"],
                                                loaded_master_cal_date=template["calibration_date"]))
        loaded = draft.append("readings", dict(template["readings"][0], series_1="10.006",
                                               series_2="10.006", series_3="10.006"))
        loaded.self_error_length = "0"
        with self.assertRaisesRegex(frappe.ValidationError, "from the selected Calibration Master"):
            draft.insert()
        loaded.self_error_length = "0.002"
        draft.append("additional_masters", dict(axis_number=1, calibration_master=self.master))
        with self.assertRaisesRegex(frappe.ValidationError, "once per axis"):
            draft.insert()
        draft.remove(draft.additional_masters[-1])
        draft.insert().reload()
        result = draft.results[0]
        self.assertEqual((len(draft.results), result.minimum_um, result.maximum_um, result.span_um), (1, 1, 4, 3))
        self.assertEqual(draft.readings[1].source_calibration_master, other.name)
        draft.set("additional_masters", [])
        with self.assertRaisesRegex(frappe.ValidationError, "Clear the saved readings for Axis 1"):
            draft.save()
        self.action(draft.reload(), SEND, self.engineer)
        frappe.db.set_value(other.doctype, other.name, "certificate_number", "DIFFERENT-REVISION")
        with self.assertRaisesRegex(frappe.ValidationError, "revision for Axis 1 has changed"):
            self.action(draft.reload(), ISSUE, self.manager)
        frappe.db.set_value(other.doctype, other.name, "certificate_number", "ADDITIONAL-CERT")
        issued = self.action(draft.reload(), ISSUE, self.manager)
        self.assertEqual(issued.additional_masters[0].master_certificate_no_snapshot, "ADDITIONAL-CERT")
        frappe.db.set_value(other.doctype, other.name, "master_name", "Changed after issue")
        pdf = PdfReader(BytesIO(certificate_pdf(issued.reload(), "https://example.test/verify")))
        results = " ".join(pdf.pages[1].extract_text().split())
        self.assertIn("ADDITIONAL-CERT", results)
        self.assertIn(other.master_name, results)
        self.assertNotIn("Changed after issue", results)
        self.assertIn("M2", results)
        self.assertNotIn("M2", pdf.pages[2].extract_text())

    def test_custom_group_copies_calculation_method_and_keeps_saved_setup(self):
        frappe.set_user(self.manager)
        label = "Parallelism " + frappe.generate_hash(length=6)
        group = frappe.get_doc(doctype="Calibration Measurement Group", group_name=label,
                               calculation_method="Squareness", requires_mpe=0).insert()
        model = self.make_model([dict(measurement_group_link=group.name, unit_system="Metric", measuring_range="50 mm")])
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        values = dict(device_model=model.name, customer_instrument=instrument.name,
                      readings=[dict(nominal_mm="10", self_error_length="0.001", series_1="0.005")])
        draft = self.make_certificate(**values).insert()
        self.assertEqual((draft.results[0].measurement_group, draft.results[0].calculation_method,
                          draft.readings[0].deviation_um), (label, "Squareness", 4))
        frappe.set_user(self.manager)
        group.calculation_method = "Length"
        group.requires_mpe = 1
        group.save()
        self.action(draft, SEND, self.engineer)
        issued = self.action(draft, ISSUE, self.manager)
        self.assertEqual((issued.results[0].calculation_method, issued.readings[0].deviation_um), ("Squareness", 4))
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        self.assertIn("Nominal Height (mm)", " ".join(pdf.pages[2].extract_text().split()))
        frappe.set_user(self.engineer)
        fresh = self.make_certificate(**values).insert()
        self.assertEqual((fresh.results[0].calculation_method, fresh.results[0].group_requires_mpe), ("Length", 1))
        self.assertEqual(fresh.readings[0].deviation_um, -9996)

    def test_first_series_is_required_and_other_series_are_optional_through_issue(self):
        master = frappe.get_doc(
            doctype="Calibration Master", master_name=frappe.generate_hash(length=12),
            unit_system="Metric", certificate_number="OPTIONAL-SERIES-REFERENCE",
            calibration_date=add_days(nowdate(), -1), next_due_date=add_days(nowdate(), 30),
            readings=[dict(nominal_size="10", self_error="0"), dict(nominal_size="200", self_error="-0.002")],
        ).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate(readings=[
            dict(nominal_mm="10", self_error_length="0", series_1="10.001"),
        ])
        draft.results[0].calibration_master = master.name
        draft.insert()

        def add_reading(**series):
            draft.reload()
            draft.results[0].loaded_master_cert_no = master.certificate_number
            draft.results[0].loaded_master_cal_date = master.calibration_date
            draft.append("readings", dict(nominal_mm="200", self_error_length="-0.002",
                                          source_calibration_master=master.name, **series))

        add_reading()
        with self.assertRaisesRegex(frappe.ValidationError, "Series 1"):
            draft.save()
        add_reading(series_1="200", series_2="bad")
        with self.assertRaisesRegex(frappe.ValidationError, "Series 2 must be a finite number"):
            draft.save()
        add_reading(series_1="200")
        draft.save().reload()
        self.assertEqual((draft.readings[1].average_mm, draft.readings[1].deviation_um), (200, 2))
        draft.readings[1].series_3 = "200.004"
        draft.save().reload()
        self.assertEqual((draft.readings[1].average_mm, draft.readings[1].deviation_um), (200.002, 4))
        self.action(draft, SEND, self.engineer)
        name = draft.readings[1].name
        frappe.db.set_value("Calibration Reading", name, "series_1", None)
        with self.assertRaisesRegex(frappe.ValidationError, "Series 1"):
            self.action(draft.reload(), ISSUE, self.manager)
        frappe.db.set_value("Calibration Reading", name, "series_1", "200")
        issued = self.action(draft.reload(), ISSUE, self.manager)
        self.assertEqual(issued.readings[1].deviation_um, 4)
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        text = " ".join(pdf.pages[2].extract_text().split())
        self.assertIn("Deviation (µm)", text)
        self.assertIn("200.0020 4.00", text)

    def test_squareness_subtracts_height_correction_from_length_input(self):
        from osduo_calibration.calibration.doctype.calibration_master.calibration_master import get_axis_readings

        master = frappe.get_doc(
            doctype="Calibration Master", master_name="Squareness heights " + frappe.generate_hash(length=8),
            unit_system="Metric", certificate_number="HEIGHTS-1",
            calibration_date=add_days(nowdate(), -1), next_due_date=add_days(nowdate(), 10),
            readings=[dict(nominal_size="100", self_error="0.0032"), dict(nominal_size="200", self_error="0.0040")],
        ).insert()
        frappe.set_user(self.engineer)
        template = get_axis_readings(master.name, "Metric")
        draft = self.make_certificate(results=[
            dict(measurement_group="Frontal Squareness", uncertainty_um="1"),
        ], additional_masters=[
            dict(axis_number=1, calibration_master=master.name, loaded_master_cert_no=template["certificate_number"],
                 loaded_master_cal_date=template["calibration_date"]),
        ], readings=[dict(reading, series_1=series)
                     for reading, series in zip(template["readings"], ("0", "0.002"))]).insert()
        self.assertTrue(draft.squareness_length_input)
        self.assertEqual([reading.deviation_um for reading in draft.readings], [-3.2, -2])
        self.assertEqual([reading.average_mm for reading in draft.readings], [0, .002])
        self.action(draft, SEND, self.engineer)
        issued = self.action(draft, ISSUE, self.manager)
        data = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        self.assertIn("HEIGHTS-1", data.pages[1].extract_text())
        plot = DeviationPlot(issued.readings, issued.results[0], True, error_display_v2=True)
        self.assertEqual(plot.points, [(100, -3.2), (200, -2)])
        self.assertEqual(plot.deviation_ticks([-3.2, -2, 0, 2]), [-6, -4, -2, 0, 2, 4, 6])
        self.assertEqual(plot.deviation_ticks([0]), [-.03, -.02, -.01, 0, .01, .02, .03])
        text = " ".join(data.pages[2].extract_text().split())
        for value in ("Measurement height (mm)", "Nominal Height (mm)", "Self Error (mm)",
                      "Series 1 (mm)", "Series 2 (mm)", "Series 3 (mm)", "Average (mm)", "Deviation (µm)",
                      "-6.00", "6.00", "0.00",
                      "100.0000 0.0032 0.0000 0.0000 -3.20", "200.0000 0.0040 0.0020 0.0020 -2.00"):
            self.assertIn(value, text)
        for excluded in ("Master", "Combination", "Measured Squareness"):
            self.assertNotIn(excluded, text)

    def test_legacy_squareness_inputs_and_inches_calculation_keep_their_units(self):
        from osduo_calibration.calculations import reading_values

        row = frappe._dict(nominal_mm="1", series_1="0.000002", self_error_length="0.000004")
        self.assertEqual(reading_values(row, "Squareness", "Inches", squareness_length_input=True)[2], -2)
        frappe.set_user(self.engineer)
        draft = self.make_certificate(results=[dict(measurement_group="Frontal Squareness", uncertainty_um="1",
                                                     calibration_master=self.master)], readings=[
            dict(nominal_mm="100", self_error_length="0.0040", series_1="0.0041"),
        ]).insert()
        row = draft.readings[0]
        frappe.db.set_value(draft.doctype, draft.name, "squareness_length_input", 0)
        frappe.db.set_value(row.doctype, row.name, "series_1", "4.1")
        draft.reload()
        draft.squareness_length_input = 1  # The saved unit convention is authoritative.
        draft.save()
        self.assertFalse(draft.squareness_length_input)
        self.assertEqual((draft.readings[0].series_1, draft.readings[0].deviation_um), ("4.1", 0.1))

    def test_calibration_doctypes_grant_system_manager_standard_access(self):
        doctypes = frappe.get_all("DocType", filters={"module": "Calibration", "istable": 0}, pluck="name")
        self.assertIn("Calibration Measurement Group", doctypes)
        self.assertIn("Calibration Certificate", doctypes)
        for doctype in doctypes:
            meta = frappe.get_meta(doctype)
            manager = next(row for row in meta.permissions if row.role == "System Manager" and row.permlevel == 0)
            rights = ("select", "read", "write", "create", "delete", "report", "export", "import", "share", "print", "email")
            if meta.is_submittable:
                rights += ("submit", "cancel", "amend")
            self.assertTrue(all(manager.get(right) for right in rights), doctype)

    def test_system_manager_can_cancel_and_delete_drafts_but_keeps_cancelled_qr(self):
        issued = self.issue()
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        frappe.set_user("Administrator")
        user = self.make_user(f"cal-admin-{frappe.generate_hash(length=8)}@example.test", "System Manager")
        frappe.set_user(user)
        self.assertNotIn(MANAGER, frappe.get_roles())
        frappe.delete_doc(draft.doctype, draft.name)
        self.assertFalse(frappe.db.exists(draft.doctype, draft.name))
        issued.reload().cancel()
        self.assertEqual(issued.reload().docstatus, 2)
        with self.assertRaisesRegex(frappe.ValidationError, "traceability and QR verification"):
            frappe.delete_doc(issued.doctype, issued.name)
        self.assertEqual(self.verify(issued.verification_token).status, "Cancelled")

    def test_device_model_supplies_range_and_issued_pdf_keeps_snapshot(self):
        other_type = frappe.get_doc(doctype="Calibration Device Type", device_type=frappe.generate_hash(length=12)).insert()
        frappe.set_user(self.engineer)
        draft = self.make_certificate(device_type=other_type.name, brand=None).insert()
        self.assertEqual((draft.device_type, draft.instrument_type, draft.instrument_model, draft.results[0].measuring_range),
                         (self.device_type.name, self.device_type.device_type, self.device_model.model, "10 mm"))
        self.assertEqual((draft.brand, draft.discipline, draft.category),
                         (self.brand, self.discipline.discipline_name, self.category.category_name))
        self.assertEqual(draft.results[0].calibration_range, "10 mm")
        draft.results[0].measuring_range = "tampered"
        draft.results[0].calibration_range = "2 to 6 mm"
        draft.save()
        self.assertEqual(draft.reload().results[0].measuring_range, "10 mm")
        self.assertEqual(draft.results[0].calibration_range, "2 to 6 mm")
        self.action(draft, SEND, self.engineer)
        self.action(draft, ISSUE, self.manager)
        axis = frappe.get_doc("Calibration Device Model", self.device_model.name).axis_configurations[0]
        frappe.db.set_value(axis.doctype, axis.name, "measuring_range", "50 mm")
        self.assertEqual(draft.reload().results[0].measuring_range, "10 mm")

    def test_device_model_configures_ordered_axes_with_independent_units(self):
        frappe.set_user(self.manager)
        model = frappe.get_doc(
            doctype="Calibration Device Model", model=frappe.generate_hash(length=12),
            device_type=self.device_type.name, measuring_axes=3,
        )
        for group, span, resolution, coefficient, system in (
            ("External", "0–150 mm", "0.01 mm", "11.5 µm/m/°C", "Metric"),
            ("Internal", "0–6 in", "0.0005 in", "6.4 µin/in/°F", "Inches"),
            ("Depth", "0–140 mm", "0.01 mm", None, "Metric"),
        ):
            entry = frappe.get_doc(doctype="Calibration Measurement Group", group_name=f"{group} {model.model}",
                                   calculation_method="Length").insert()
            model.append("axis_configurations", {
                "measurement_group_link": entry.name, "measuring_range": span, "least_count": resolution,
                "thermal_expansion": coefficient, "unit_system": system,
            })
        model.insert().reload()
        rows = model.axis_configurations
        self.assertEqual([(row.idx, row.measurement_group_link, row.unit_system) for row in rows],
                         [(1, f"External {model.model}", "Metric"), (2, f"Internal {model.model}", "Inches"),
                          (3, f"Depth {model.model}", "Metric")])
        self.assertEqual((rows[1].measuring_range, rows[1].least_count, rows[1].thermal_expansion),
                         ("0–6 in", "0.0005 in", "6.4 µin/in/°F"))

    def test_device_model_requires_matching_axis_count_and_supported_units(self):
        frappe.set_user(self.manager)
        model = frappe.get_doc(
            doctype="Calibration Device Model", model=frappe.generate_hash(length=12),
            device_type=self.device_type.name, measuring_axes=2,
        )
        with self.assertRaisesRegex(frappe.ValidationError, "2 required"):
            model.insert()
        model.measuring_axes = 0
        with self.assertRaisesRegex(frappe.ValidationError, "must be at least 1"):
            model.insert()
        model.measuring_axes = 1
        axis = model.append("axis_configurations", {
            "measurement_group_link": "Height", "measuring_range": "10 mm", "unit_system": "Other",
        })
        with self.assertRaisesRegex(frappe.ValidationError, "Metric"):
            model.insert()
        axis.unit_system = "Metric"
        model.insert().reload()
        self.assertEqual(model.axis_configurations[0].axis_no, 1)
        model.set("axis_configurations", [])
        with self.assertRaisesRegex(frappe.ValidationError, "every measuring axis"):
            model.save()

    def test_selecting_customer_instrument_pinpoints_incompatible_second_axis(self):
        from osduo_calibration.calibration.doctype.calibration_instrument.calibration_instrument import certificate_defaults
        from osduo_calibration.device_catalog import get_certificate_model_setup

        disabled = frappe.get_doc(doctype="Calibration Measurement Group", group_name=frappe.generate_hash(length=12),
                                 calculation_method="Length", disabled=1).insert()
        model = self.make_model([
            dict(axis_no=2, measurement_group_link=disabled.name, measuring_range="0–6 in", unit_system="Inches"),
            dict(axis_no=1, measurement_group_link="Height", measuring_range="0–150 mm", unit_system="Metric"),
        ])
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        with self.assertRaisesRegex(frappe.ValidationError, "enabled Measurement Group for Axis 2"):
            certificate_defaults(instrument.name)
        with self.assertRaisesRegex(frappe.ValidationError, "enabled Measurement Group for Axis 2"):
            get_certificate_model_setup(model.name)

        frappe.set_user("Administrator")
        axis = model.axis_configurations[0]
        axis.measurement_group_link = "Z Axis"
        model.save()
        frappe.set_user(self.engineer)
        self.assertEqual(certificate_defaults(instrument.name)["device_model"], model.name)
        self.assertEqual(
            [(row["axis_number"], row["measurement_group"], row["unit_system"])
             for row in get_certificate_model_setup(model.name)["axes"]],
            [(1, "Height", "Metric"), (2, "Z Axis", "Inches")],
        )
        # An old or imported child row may bypass the Model form's checks.
        frappe.db.set_value(axis.doctype, axis.name, "unit_system", "")
        with self.assertRaisesRegex(frappe.ValidationError, "Axis 2.*Metric or Inches"):
            certificate_defaults(instrument.name)
        frappe.db.set_value(axis.doctype, axis.name, {"unit_system": "Inches", "axis_no": 1})
        with self.assertRaisesRegex(frappe.ValidationError, "every measuring axis"):
            certificate_defaults(instrument.name)
        frappe.db.set_value(model.doctype, model.name, "measuring_axes", 1)
        self.assertEqual(certificate_defaults(instrument.name)["device_model"], model.name)

    def test_model_switch_requires_clearing_readings_and_replaces_setup(self):
        model = self.make_model([
                dict(axis_no=2, measurement_group_link="X Axis", measuring_range="0–6 in", unit_system="Inches"),
                dict(axis_no=1, measurement_group_link="Height", measuring_range="0–150 mm", unit_system="Metric",
                     least_count="0.001 mm", thermal_expansion="11.5 µm/m/°C"),
        ])
        model.axis_configurations[1].axis_no = 2
        with self.assertRaisesRegex(frappe.ValidationError, "every measuring axis"):
            model.save()
        model.reload()

        frappe.set_user(self.engineer)
        empty = self.make_certificate(device_model=model.name, results=[], readings=[])
        empty.set_device_snapshots()
        self.assertEqual(empty.measuring_axes, 2)
        self.assertEqual([(row.axis_number, row.measurement_group, row.unit_system) for row in empty.results],
                         [(1, "Height", "Metric"), (2, "X Axis", "Inches")])
        self.assertEqual(empty.results[0].least_count, "0.001 mm")
        self.assertEqual(empty.results[0].thermal_expansion, "11.5 µm/m/°C")
        self.assertEqual(empty.results[1].measuring_range, "0–6 in")
        for row in empty.results:
            row.uncertainty_um = "1"
        empty.insert()

        populated = self.make_certificate().insert()
        instrument = self.make_instrument(device_model=model.name)
        populated.customer_instrument = instrument.name
        with self.assertRaisesRegex(frappe.ValidationError, "Clear the previous readings"):
            populated.save()
        populated.reload()
        populated.customer_instrument = instrument.name
        populated.set("readings", [])
        populated.set("results", [dict(axis_number=i, uncertainty_um="1") for i in (1, 2)])
        populated.save().reload()
        self.assertEqual(populated.measuring_axes, 2)
        self.assertEqual([r.calibration_range for r in populated.results], ["0–150 mm", "0–6 in"])
        self.assertFalse(populated.readings)
        self.assertFalse(populated.results[0].calibration_master)

    def test_one_physical_axis_can_have_three_independent_measurement_groups(self):
        from osduo_calibration.device_catalog import get_certificate_model_setup
        from osduo_calibration.pdf import axis_label, axis_masters, repeatability_chart_data

        self.legacy_fixture.stop()
        frappe.set_user("Administrator")
        rotary = frappe.get_doc(doctype="Calibration Measurement Group", group_name=frappe.generate_hash(length=12),
                               calculation_method="Squareness", requires_mpe=1).insert().name
        groups = ["Z Axis", rotary, "Frontal Squareness"]
        configs = [dict(axis_no=1, measurement_group_link=group, unit_system="Metric",
                        measuring_range="50 mm", mpe_base_um="5") for group in groups]
        points = [dict(measurement_group_link=group, nominal_size="50", repeatability=1,
                       repeatability_count=3, repeatability_rmpe=str(index + 4),
                       repeatability_use_range=int(index == 1)) for index, group in enumerate(groups)]
        model = self.make_model(configs, measuring_axes=1, axis_1_nominal_sizes=points)
        setup = get_certificate_model_setup(model.name)
        self.assertEqual([(row["physical_axis_no"], row["axis_number"]) for row in setup["axes"]],
                         [(1, 1), (1, 7), (1, 13)])
        self.assertEqual(setup["nominal_sizes"], {1: ["50"], 7: ["50"], 13: ["50"]})
        self.assertEqual([setup["repeatability"][str(slot)][0]["method"] for slot in (1, 7, 13)],
                         ["2s", "range", "2s"])

        masters = []
        for index in range(3):
            masters.append(frappe.get_doc(
                doctype="Calibration Master", master_name=frappe.generate_hash(length=12), unit_system="Metric",
                certificate_number=f"REF-GROUP-{index}", calibration_date=add_days(nowdate(), -1),
                next_due_date=add_days(nowdate(), 1),
                readings=[dict(nominal_size="50", self_error=f"0.00{index + 1}")],
            ).insert().name)
        frappe.set_user(self.engineer)
        draft = self.make_certificate(
            device_model=model.name, readings=[],
            results=[dict(axis_number=slot, calibration_master=master, coverage_factor="2", confidence_percent="95")
                     for slot, master in ((1, masters[0]), (7, None), (13, masters[2]))],
            additional_masters=[dict(axis_number=1, measurement_group_link=rotary, calibration_master=masters[1])],
        ).insert()
        self.assertEqual(draft.measuring_axes, 1)
        self.assertEqual([(row.measurement_slot, row.source_calibration_master) for row in draft.readings],
                         list(zip((1, 7, 13), masters)))
        self.assertFalse(draft.axis_2_readings)
        for row in draft.readings:
            row.series_1 = "50.002" if row.measurement_slot == 1 else "0.002"
        for row in draft.repeatability_readings:
            row.measured_value = "50.003" if row.sequence == 3 else "50"
        draft.save()
        draft.readings[1].measurement_slot = 13
        with self.assertRaisesRegex(frappe.ValidationError, "cannot be moved"):
            draft.save()
        draft.reload()
        frappe.set_user("Administrator")
        model.reload()
        model.measuring_axes = 2
        model.axis_configurations[1].axis_no = 2
        model.remove(model.axis_1_nominal_sizes[1])
        model.append("axis_2_nominal_sizes", points[1])
        model.save()
        self.assertEqual(get_certificate_model_setup(model.name)["header"]["measuring_axes"], 2)
        frappe.set_user(self.engineer)
        draft.save()
        self.assertEqual(draft.measuring_axes, 1)
        self.assertEqual([row.axis_number for row in draft.results], [1, 7, 13])
        self.action(draft, SEND, self.engineer)
        issued = self.action(draft, ISSUE, self.manager)
        self.assertEqual([axis_label(row) for row in issued.results], [f"Axis 1 · {group}" for group in groups])
        self.assertEqual([axis_masters(issued, row)[0].calibration_master for row in issued.results], masters)
        _, traces, _ = repeatability_chart_data(issued, issued.results)
        self.assertEqual([(trace["axis"], trace["slot"]) for trace in traces], [(1, 1), (1, 7), (1, 13)])
        self.assertEqual([trace["position"] for trace in traces], ["50.001 mm", "50 mm", "50 mm"])
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        text = "\n".join(page.extract_text() for page in pdf.pages)
        self.assertEqual(text.count("REPEATABILITY CHART - ALL STUDIED AXES"), 1)
        self.assertNotIn("AXIS 7", text)
        self.assertNotIn("AXIS 13", text)

    def test_six_axis_model_accepts_eighteen_groups_and_rejects_a_fourth(self):
        from osduo_calibration.device_catalog import get_certificate_model_setup

        groups = ["Z Axis", "Frontal Squareness", "Height"]
        rows = [dict(axis_no=axis, measurement_group_link=group, unit_system="Metric", measuring_range="50 mm")
                for axis in range(1, 7) for group in groups]
        model = self.make_model(rows, measuring_axes=6)
        self.assertEqual(len(get_certificate_model_setup(model.name)["axes"]), 18)
        model.append("axis_configurations", {**rows[0], "measurement_group_link": "X Axis"})
        with self.assertRaisesRegex(frappe.ValidationError, "at most 3 measurement groups"):
            model.save()
        model.reload()
        model.append("axis_1_nominal_sizes", {"nominal_size": "50"})
        with self.assertRaisesRegex(frappe.ValidationError, "select a configured Measurement Group"):
            model.save()

    def test_device_model_axis_validation_returns_actionable_errors(self):
        from osduo_calibration.device_catalog import read_certificate_model

        model = self.make_model([dict(axis_no=1, measurement_group_link="Z Axis",
                                     unit_system="Metric", measuring_range="50 mm")])
        model.measuring_axes = 0
        with self.assertRaisesRegex(frappe.ValidationError, "Measuring Axes must be between"):
            model.save()
        model.reload()
        model.axis_configurations[0].expanded_uncertainty = "0"
        with self.assertRaisesRegex(frappe.ValidationError, "Expanded uncertainty must be greater than zero"):
            model.save()

        # A legacy/imported value may bypass the Model controller.
        frappe.db.set_value(model.doctype, model.name, "measuring_axes", 0)
        with self.assertRaisesRegex(frappe.ValidationError, "Certificates support between"):
            read_certificate_model(model.name)

    def test_model_mpe_copies_by_axis_and_preserves_saved_limits(self):
        model = self.make_model([
            dict(axis_no=2, measurement_group_link="X Axis", unit_system="Inches", measuring_range="10 in", mpe_base_um="7"),
            dict(axis_no=1, measurement_group_link="Height", unit_system="Metric", measuring_range="50 mm",
                 mpe_base_um="2", mpe_divisor="30"),
        ])
        model.axis_configurations[0].mpe_divisor = "0"
        with self.assertRaisesRegex(frappe.ValidationError, "Axis 2:.*divisor"):
            model.save()
        model.reload()
        instrument = self.make_instrument(device_model=model.name)
        frappe.set_user(self.engineer)
        doc = self.make_certificate(customer_instrument=instrument.name, device_model=model.name, readings=[], results=[
            dict(axis_number=axis, uncertainty_um="1", mpe_base_um="99", mpe_divisor="100")
            for axis in (1, 2)
        ]).insert()

        def limits(doc):
            return [(row.mpe_base_um, row.mpe_divisor or None) for row in doc.results]

        self.assertEqual(limits(doc), [("2", "30"), ("7", None)])
        frappe.set_user("Administrator")
        model.axis_configurations[1].mpe_base_um = "5"
        model.save()
        frappe.set_user(self.engineer)
        doc.results[0].mpe_base_um = "99"
        self.assertEqual(limits(doc.save().reload()), [("2", "30"), ("7", None)])
        fresh = self.make_certificate(customer_instrument=instrument.name, device_model=model.name, readings=[], results=[
            dict(axis_number=axis, uncertainty_um="1") for axis in (1, 2)
        ]).insert()
        self.assertEqual(limits(fresh), [("5", "30"), ("7", None)])

    def test_traceability_migration_numbers_legacy_axes_and_keeps_workflow_idempotent(self):
        from osduo_calibration.install import WORKFLOW
        from osduo_calibration.patches.enable_master_traceability import execute

        axis = frappe.get_doc("Calibration Device Model", self.device_model.name).axis_configurations[0]
        frappe.db.set_value(axis.doctype, axis.name, "axis_no", 0)
        execute()
        execute()
        self.assertEqual(frappe.db.get_value(axis.doctype, axis.name, "axis_no"), axis.idx)
        workflow = frappe.get_doc("Workflow", WORKFLOW)
        self.assertEqual(sum(row.state == PENDING and row.action == RETURN for row in workflow.transitions), 1)

    def test_classification_migration_links_catalogs_and_keeps_archived_ranges(self):
        from osduo_calibration.patches.link_device_model_classification import execute

        model = self.make_model([dict(measurement_group_link="Height", measuring_range="10 mm", unit_system="Metric")])
        frappe.db.set_value(model.doctype, model.name, {
            "discipline_link": None, "category_link": None,
            "calibration_discipline": "Legacy dimension", "category": "Legacy height instrument",
        })
        issued = self.issue()
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        frappe.set_user("Administrator")
        for doc in (issued, draft):
            frappe.db.set_value(doc.doctype, doc.name, {"model_axes_v2": 0, "calibration_range": "1 to 5 mm"})
            frappe.db.set_value("Calibration Result", doc.results[0].name, "calibration_range", None)
        execute()
        self.assertEqual(draft.reload().results[0].calibration_range, "1 to 5 mm")
        self.assertFalse(issued.reload().results[0].calibration_range)
        self.assertEqual(issued.calibration_range, "1 to 5 mm")
        model.reload()
        self.assertEqual(frappe.db.get_value("Calibration Discipline", model.discipline_link, "discipline_name"),
                         "Legacy dimension")
        self.assertEqual(frappe.db.get_value("Calibration Device Category", model.category_link, "category_name"),
                         "Legacy height instrument")
        classification = (model.discipline_link, model.category_link)
        execute()
        model.reload()
        self.assertEqual((model.discipline_link, model.category_link), classification)

    def test_device_catalog_migrates_open_links_without_rewriting_issued_rows(self):
        from osduo_calibration.patches.link_calibration_device_catalog import execute

        issued = self.issue()
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        frappe.set_user("Administrator")
        for doc in (draft, issued):
            frappe.db.set_value(doc.doctype, doc.name, {
                "device_type": None, "device_model": None, "instrument_model": "Legacy model",
                "measuring_range": "50 mm", "thermal_expansion": None,
            })
        execute()
        model = draft.reload().device_model
        self.assertTrue(model)
        execute()
        self.assertEqual(draft.reload().device_model, model)
        self.assertEqual(frappe.db.get_value("Calibration Device Model", model, "measuring_range"), "50 mm")
        migrated = frappe.get_doc("Calibration Device Model", model)
        self.assertFalse(migrated.axis_configurations)
        migrated.save()  # A legacy model remains usable until the lab configures it.
        self.assertFalse(issued.reload().device_model)
        self.assertEqual(issued.instrument_model, "Legacy model")

    def test_catalog_migration_links_open_certificates_without_rewriting_archives(self):
        from osduo_calibration.patches.link_calibration_catalogs import execute
        from osduo_calibration.patches.show_certificate_workflow_status import move_open_references

        issued = self.issue()
        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        self.action(draft, SEND, self.engineer)
        frappe.set_user("Administrator")
        for doc in (draft, issued):
            frappe.db.set_value(doc.doctype, doc.name, {
                "report_precision_v2": 0, "metrology_precision": 0, "error_display_precision_v2": 0,
                "procedure_reference": "LAB <legacy> / 01", "reference_method": "Legacy comparison method",
            })
            frappe.db.set_value("Calibration Result", doc.results[0].name, {
                "calibration_master": None, "reference_standard": self.standard,
                "calibration_procedure": None, "device_reference_standard": None,
                "procedure_name_snapshot": None, "standard_name_snapshot": None,
                "master_name_snapshot": None, "master_serial_no_snapshot": None,
                "master_certificate_no_snapshot": None, "master_calibration_date_snapshot": None,
                "master_next_due_date_snapshot": None,
            })

        execute()
        execute()  # The patch is safe to rerun.
        move_open_references()
        move_open_references()
        draft.reload()
        self.assertEqual(draft.workflow_state, PENDING)
        self.assertEqual(draft.results[0].calibration_master, self.master)
        self.assertEqual(frappe.db.get_value("Calibration Procedure", draft.results[0].calibration_procedure, "procedure_name"),
                         "LAB &lt;legacy&gt; / 01")
        self.assertEqual(frappe.db.get_value("Reference Standard", draft.results[0].device_reference_standard, "standard_name"),
                         "Legacy comparison method")

        issued.reload()
        self.assertFalse(issued.results[0].calibration_procedure)
        self.assertFalse(issued.results[0].device_reference_standard)
        self.assertFalse(issued.results[0].calibration_master)
        self.assertFalse(issued.report_precision_v2)
        pdf = PdfReader(BytesIO(certificate_pdf(issued, "https://example.test/verify")))
        text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
        self.assertIn("Procedure / Reference Method", text)
        self.assertNotIn("Master Validity", text)
        self.assertIn("1.00", text.split())
        self.assertNotIn("1.0000", text.split())

    def test_migrate_pending_reference_and_length_units(self):
        from osduo_calibration.patches.migrate_reading_length_units import execute

        frappe.set_user(self.engineer)
        draft = self.make_certificate().insert()
        self.action(draft, SEND, self.engineer)
        square = self.make_certificate(results=[dict(measurement_group="Frontal Squareness", mpe_base_um="2",
                                                     uncertainty_um="1", calibration_master=self.master)], readings=[
            dict(nominal_mm="10", self_error_length="0", series_1="3"),
        ])
        square.insert()
        archived = self.issue()
        frappe.set_user("Administrator")
        frappe.db.set_value(square.doctype, square.name, "squareness_length_input", 0)
        for doc in (draft, square, archived):
            row = doc.readings[0]
            frappe.db.set_value(row.doctype, row.name, {"self_error_um": "-2", "self_error_length": None})
            result = doc.results[0]
            frappe.db.set_value(result.doctype, result.name, {"reference_standard": None,
                                                            "reference_standard_name": None})
        execute()
        self.assertEqual((draft.reload().workflow_state, draft.readings[0].self_error_length), (DRAFT, "-0.002"))
        self.assertAlmostEqual(draft.readings[0].deviation_length, .003)
        self.assertEqual(square.reload().readings[0].self_error_length, "-0.002")
        self.assertAlmostEqual(square.readings[0].deviation_length, .005)
        self.assertEqual((archived.reload().workflow_state, archived.readings[0].self_error_um), (ISSUED, "-2"))
        self.assertFalse(archived.readings[0].self_error_length)

    def test_signed_upgrade_recalculates_pending_without_rewriting_issued(self):
        from osduo_calibration.patches.recalculate_signed_deviations import execute

        readings = [dict(nominal_mm="300", self_error_length="0.005", series_1="300.001",
                         series_2="300.001", series_3="300.001")]
        frappe.set_user(self.engineer)
        draft = self.make_certificate(readings=readings).insert()
        self.action(draft, SEND, self.engineer)
        issued = self.issue(readings=readings)
        frappe.set_user("Administrator")
        for doc in (draft, issued):
            frappe.db.set_value(doc.doctype, doc.name, "signed_deviation", 0)
            row = doc.readings[0]
            frappe.db.set_value(row.doctype, row.name, {"deviation_length": 0.006, "deviation_um": 6})
            result = doc.results[0]
            frappe.db.set_value(result.doctype, result.name, {"minimum_um": 6, "maximum_um": 6})

        execute()
        self.assertEqual((draft.reload().workflow_state, draft.readings[0].deviation_length), (DRAFT, -.004))
        self.assertEqual((draft.results[0].minimum_um, draft.results[0].maximum_um, draft.results[0].span_um),
                         (-4, -4, 0))
        self.assertEqual(draft.readings[0].self_error_length, "0.005")
        self.assertEqual((issued.reload().workflow_state, issued.readings[0].deviation_length), (ISSUED, .006))
        self.assertFalse(issued.signed_deviation)

    def test_unit_changes_do_not_reinterpret_saved_readings(self):
        frappe.set_user(self.engineer)
        doc = self.make_certificate().insert()
        doc.results[0].unit_system = "Inches"
        doc.save()
        self.assertEqual(doc.reload().results[0].unit_system, "Metric")
        self.assertEqual(len(doc.readings), 1)

    def test_brand_link_and_issued_make_snapshot(self):
        frappe.set_user(self.engineer)
        model = self.make_model([dict(measurement_group_link="Height", measuring_range="10 mm", unit_system="Metric")],
                                brand=None)
        with self.assertRaisesRegex(frappe.ValidationError, "Set the Make"):
            self.make_certificate(device_model=model.name).insert()
        doc = self.issue(instrument_make="free text")
        self.assertEqual(doc.instrument_make, self.brand)
        frappe.set_user("Administrator")
        frappe.db.savepoint("test_brand_snapshot")
        try:
            frappe.db.set_value("Brand", self.brand, "brand", "Renamed after issue")
            self.assertEqual(doc.reload().instrument_make, self.brand)
        finally:
            frappe.db.rollback(save_point="test_brand_snapshot")

    def test_legacy_brand_migration_keeps_issued_snapshots(self):
        from osduo_calibration.patches.link_draft_brands import execute

        frappe.set_user(self.engineer)
        unknown = self.make_certificate().insert()
        known = self.make_certificate().insert()
        self.action(unknown, SEND, self.engineer)
        self.action(known, SEND, self.engineer)
        issued = self.issue()
        token = issued.verification_token
        frappe.set_user("Administrator")
        for doc in (known, unknown, issued):
            frappe.db.set_value(doc.doctype, doc.name, "brand", None)
        frappe.db.set_value(unknown.doctype, unknown.name, "instrument_make", "Unknown legacy make")
        execute()
        self.assertEqual((known.reload().brand, known.workflow_state), (self.brand, PENDING))
        self.assertEqual((unknown.reload().brand, unknown.workflow_state), (None, DRAFT))
        self.assertEqual((issued.reload().instrument_make, issued.verification_token), (self.brand, token))
        self.assertFalse(issued.brand)

    def test_upgrade_splits_legacy_pending_readings_without_touching_issued_records(self):
        from osduo_calibration.patches.migrate_measurement_axes_and_series import execute

        frappe.set_user(self.engineer)
        doc = self.make_certificate(measuring_axes=2, results=[
            dict(measurement_group=group, mpe_base_um="2", uncertainty_um="1",
                 coverage_factor="2", confidence_percent="95", calibration_master=self.master)
            for group in ("Height", "Frontal Squareness")
        ], axis_2_readings=[dict(nominal_mm="10", self_error_length="0", series_1="0.003")]).insert()
        self.action(doc, SEND, self.engineer)
        issued = self.issue()
        token, number = issued.verification_token, issued.certificate_number
        frappe.set_user("Administrator")
        for row in doc.results:
            frappe.db.set_value(row.doctype, row.name, "axis_number", 0)
        frappe.db.set_value(doc.readings[0].doctype, doc.readings[0].name, "measurement_group", "Height")
        second = doc.axis_2_readings[0]
        frappe.db.set_value(second.doctype, second.name, {
            "parentfield": "readings", "idx": 2, "measurement_group": "Frontal Squareness",
        })
        frappe.db.set_value(doc.doctype, doc.name, {"measuring_axes": 1, "certificate_number": "LEGACY-DRAFT"})
        execute()
        doc.reload()
        self.assertEqual((doc.workflow_state, doc.measuring_axes, doc.certificate_number), (DRAFT, 2, None))
        self.assertEqual([row.axis_number for row in doc.results], [1, 2])
        self.assertEqual([row.name for row in doc.axis_2_readings], [second.name])
        self.assertEqual((issued.reload().verification_token, issued.certificate_number), (token, number))
        self.action(doc, SEND, self.engineer)
        self.action(doc, ISSUE, self.manager)
        self.assertEqual(doc.axis_2_readings[0].deviation_um, 3)

    def test_approval_requires_one_setup_row_and_readings_per_axis(self):
        frappe.set_user(self.engineer)
        doc = self.make_certificate(readings=[]).insert()
        doc.set("results", [])
        with self.assertRaisesRegex(frappe.ValidationError, "Axis rows are supplied"):
            doc.save()
        with self.assertRaisesRegex(frappe.ValidationError, "at least one reading for Axis 1"):
            self.action(doc.reload(), SEND, self.engineer)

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
        self.assertEqual(amended.name, f"{doc.name}-1")
        self.assertEqual(amended.workflow_state, DRAFT)
        self.assertFalse(amended.verification_token)
        self.action(amended, SEND, self.engineer)
        self.action(amended, ISSUE, self.manager)
        self.assertEqual(amended.certificate_number, amended.name)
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

    def test_sticker_compacts_address_without_duplicate_punctuation(self):
        doc = self.issue()
        doc.issuer_address = "Office 202, Equinox, \n  , \nPune,\nIndia"
        pdf = PdfReader(BytesIO(sticker_pdf(doc, "https://example.test/verify")))
        self.assertEqual(len(pdf.pages), 1)
        page = pdf.pages[0]
        fonts = {str(font.get_object()["/BaseFont"]).split("+")[-1]
                 for font in page["/Resources"]["/Font"].get_object().values()}
        self.assertEqual(fonts, {"Inter-Regular", "Inter-Bold"})
        self.assertIn("Office 202, Equinox · Pune · India", page.extract_text())
        self.assertAlmostEqual(float(page.mediabox.width), 87 * 72 / 25.4, places=3)
        self.assertAlmostEqual(float(page.mediabox.height), 46 * 72 / 25.4, places=3)

    def test_official_download_and_verification_responses_are_not_cached(self):
        from osduo_calibration.www.calibration_verification import prevent_caching

        for path in ("/calibration-verification", "/api/method/osduo_calibration.api.download_pdf",
                     "/api/v1/method/osduo_calibration.api.download_pdf",
                     "/api/v2/method/osduo_calibration.api.download_pdf"):
            response = frappe._dict(headers={})
            prevent_caching(frappe._dict(path=path), response)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        response = frappe._dict(headers={})
        prevent_caching(frappe._dict(path="/app/calibration-certificate"), response)
        self.assertNotIn("Cache-Control", response.headers)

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
        page_context = self.verification_context(doc.verification_token)
        context = frappe._dict(page_context.calibration_verification)
        self.assertEqual((context.status, context.issuer_name), ("Issued", self.company))
        self.assertEqual(context.certificate_number, doc.certificate_number)
        for field in ("customer_name", "oem_serial", "calibration_date", "due_date", "ulr_number"):
            self.assertEqual(context[field], doc.get(field))
        self.assertEqual(context.instrument_description, " · ".join(
            value for value in (doc.instrument_type, doc.instrument_make, doc.instrument_model) if value
        ))
        for field in ("customer", "customer_address", "issuer_address", "sales_order", "report_notes", "readings",
                      "verification_token", "calibrated_by"):
            self.assertNotIn(field, context)
        template = "www/calibration-verification.html"
        page = frappe.render_template(template, page_context, is_path=True)
        for value in (doc.certificate_number, doc.issuer_name, doc.customer_name, doc.oem_serial,
                      doc.calibration_date, doc.due_date, context.instrument_description):
            self.assertTrue(value)
            self.assertIn(frappe.utils.escape_html(str(value)), page)
        self.assertNotIn("Not recorded", page)
        self.assertNotIn(doc.verification_token, page)
        stale_page = frappe.render_template(template, {"certificate_number": doc.certificate_number}, is_path=True)
        self.assertIn("temporarily unavailable", stale_page)
        self.assertNotIn("Not recorded", stale_page)
        unknown_page = frappe.render_template(template, self.verification_context("x" * 32), is_path=True)
        self.assertIn("No certificate matched", unknown_page)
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
