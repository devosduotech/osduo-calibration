from frappe import _


def latest_event_certificate(history):
    """Resolve each amendment chain before comparing distinct calibration events."""
    records = {row.name: row for row in history}
    roots = {}
    for row in history:
        chain = set()
        cursor = row
        while cursor.amended_from in records and cursor.name not in chain:
            chain.add(cursor.name)
            cursor = records[cursor.amended_from]
        roots[row.name] = cursor.name

    def work_date(row):
        return (str(row.calibration_date or ""), str(row.issue_date or ""), str(row.creation or ""), row.name)

    root = max(set(roots.values()), key=lambda name: work_date(records[name]))
    event = [row for row in history if roots[row.name] == root]
    superseded = {row.amended_from for row in event if row.amended_from in records}
    terminal = [row for row in event if row.name not in superseded]
    return max(terminal or event, key=lambda row: (str(row.creation or ""), row.name))


def effective_calibration(instrument, history, *, complete=True):
    summary = dict(certificate=None, certificate_number=None, calibration_date=None, due_date=None,
                   source=None, needs_review=False)
    if not complete or (not history and instrument.has_issued_certificate):
        summary["needs_review"] = True
    elif history:
        latest = latest_event_certificate(history)
        cancelled = latest.docstatus == 2
        summary.update(
            certificate=latest.name, certificate_number=latest.certificate_number,
            calibration_date=latest.calibration_date, due_date=None if cancelled else latest.due_date,
            source=_("Cancelled certificate") if cancelled else _("Issued certificate"), needs_review=cancelled,
        )
    else:
        summary.update(calibration_date=instrument.initial_calibration_date, due_date=instrument.initial_due_date)
        if summary["calibration_date"] or summary["due_date"]:
            summary["source"] = _("Initial onboarding record")
    return summary
