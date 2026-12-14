from frappe.model.document import Document


class CalibrationResult(Document):
    def get_invalid_links(self, is_submittable=False):
        invalid, cancelled = super().get_invalid_links(is_submittable=is_submittable)
        # Issued certificates retain their procedure revision, even after that
        # revision is cancelled. The certificate controller checks it at approval.
        if self.parenttype == "Calibration Certificate":
            cancelled = [link for link in cancelled if link[0] != "calibration_procedure"]
        return invalid, cancelled
