from handover.eligibility import require_eligible_impression
from handover.inspection import inspect_impression
from handover.lookup import get_closed_handover
from workshop_protocol import Problem, fields, json_text, label


def initialize_handovers(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS handovers (
            request TEXT PRIMARY KEY NOT NULL,
            sheet TEXT NOT NULL REFERENCES sheets(sheet),
            impression TEXT NOT NULL REFERENCES impressions(request),
            snapshot TEXT NOT NULL
        )
    ''')


def close_handover(db, value):
    value = fields(value, ('request', 'sheet'))
    request = label(value['request'])
    sheet = label(value['sheet'])
    previous = get_closed_handover(db, request)
    if previous is not None:
        if previous['sheet'] != sheet:
            raise Problem('handover_request_conflict', 409)
        return previous

    impression = require_eligible_impression(db, sheet)
    inspection = inspect_impression(impression)
    snapshot = {'request': request, **inspection.as_json()}
    db.execute('INSERT INTO handovers (request, sheet, impression, snapshot) VALUES (?, ?, ?, ?)',
               (request, sheet, inspection.impression, json_text(snapshot)))
    return snapshot
