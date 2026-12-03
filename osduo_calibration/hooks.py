app_name = "osduo_calibration"
app_title = "OSDuo Calibration"
app_publisher = "OSDuo"
app_description = "Create calibration certificates and stickers."
app_email = "contact@trimaster.in"

after_install = "osduo_calibration.install.ensure_roles"
after_migrate = ["osduo_calibration.install.ensure_roles"]

required_apps = ["erpnext"]
