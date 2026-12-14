import re
from html import escape, unescape

import frappe


def execute():
    # Before this schema change the body was plain text. Preserve its lines
    # and keep existing records in Draft for the lab to review and submit.
    for row in frappe.get_all("Calibration Procedure", filters={"docstatus": 0}, fields=["name", "procedure"]):
        if row.procedure and row.procedure.strip() and not re.fullmatch(r"(?:<p>(?:[^<>]*|<br>)</p>)+", row.procedure):
            html = "".join(f"<p>{escape(unescape(line), quote=False) or '<br>'}</p>"
                           for line in row.procedure.splitlines())
            frappe.db.set_value("Calibration Procedure", row.name, "procedure", html, update_modified=False)
