app_name = "trimaster_calibration"
app_title = "Trimaster Calibration"
app_publisher = "Trimaster Metrology"
app_description = "Create calibration certificates and stickers."
app_email = "contact@trimaster.in"

after_install = "trimaster_calibration.install.ensure_roles"
after_migrate = ["trimaster_calibration.install.ensure_roles"]
