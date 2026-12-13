import json
from pathlib import Path

import frappe


def execute():
    # Frappe retains existing DocPerm rows on schema sync. Apply only the
    # app's System Manager defaults; leave site Custom DocPerm overrides alone.
    for path in Path(__file__).resolve().parents[1].glob("calibration/doctype/*/*.json"):
        definition = json.loads(path.read_text())
        if definition.get("doctype") != "DocType" or definition.get("istable"):
            continue
        for defaults in definition.get("permissions", ()):
            if defaults["role"] != "System Manager":
                continue
            filters = dict(parent=definition["name"], parenttype="DocType", parentfield="permissions",
                           role=defaults["role"], permlevel=defaults.get("permlevel", 0))
            existing = frappe.db.get_value("DocPerm", filters, "name")
            if existing:
                frappe.db.set_value("DocPerm", existing, defaults, update_modified=False)
            else:
                frappe.get_doc({"doctype": "DocPerm", **filters, **defaults}).db_insert()
        frappe.clear_cache(doctype=definition["name"])
