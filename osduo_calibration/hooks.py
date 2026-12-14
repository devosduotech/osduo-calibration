app_name = "osduo_calibration"
app_title = "OSDuo Calibration"
app_publisher = "OSDuo"
app_description = "Create calibration certificates and stickers."

after_install = "osduo_calibration.install.setup_calibration"
after_migrate = ["osduo_calibration.install.setup_calibration"]

required_apps = ["erpnext"]
after_request = ["osduo_calibration.www.calibration_verification.prevent_caching"]

jinja = {"methods": ["osduo_calibration.print_formats.calibration_print_data"]}

override_whitelisted_methods = {
    "frappe.model.workflow.apply_workflow": "osduo_calibration.workflow.apply_workflow",
}

doc_events = {
    "Company": {"validate": "osduo_calibration.print_formats.validate_company_formats"},
    "Sales Order": {"on_cancel": "osduo_calibration.sales.cancel_linked_certificates"},
    "Sales Invoice": {"on_cancel": "osduo_calibration.sales.cancel_linked_certificates"},
}
