import json
from collections import defaultdict

import frappe


def execute():
    # Model sync leaves old columns in the database, but not in DocType metadata.
    child = "Calibration Master Reading"
    if not frappe.db.has_column(child, "is_combination"):
        return
    reading = frappe.qb.DocType(child)
    rows = (
        frappe.qb.from_(reading).select(reading.name, reading.parent, reading.component_sizes)
        .where((reading.is_combination == 1) & (reading.parenttype == "Calibration Master")
               & (reading.parentfield == "readings"))
        .orderby(reading.idx).run(as_dict=True)
    )
    by_master = defaultdict(list)
    for row in rows:
        by_master[row.parent].append(json.loads(row.component_sizes))
    for master, combinations in by_master.items():
        frappe.db.set_value("Calibration Master", master, "legacy_combinations", json.dumps(combinations),
                            update_modified=False)
    if rows:
        frappe.db.delete(child, {"name": ["in", [row.name for row in rows]]})
