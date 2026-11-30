"""以实际终印或实转印快照为依据的验收与封存。"""
from handover.eligibility import require_eligible_impression
from handover.inspection import inspect_impression
from handover.lookup import get_closed_handover
from transfer.alpha import film_for_delivery
from transfer.beta import get_transfer_use_for_sheet
from workshop_protocol import Problem, fields, json_text, label


def initialize_handovers(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS handovers (
            request TEXT PRIMARY KEY NOT NULL,
            sheet TEXT NOT NULL REFERENCES sheets(sheet),
            impression TEXT NOT NULL,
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

    transfer = get_transfer_use_for_sheet(db, sheet)
    if transfer is not None:
        snapshot = {'request': request, 'sheet': sheet,
                    'surface': transfer['surface'], 'transfer': transfer}
        impression = transfer['impression']
    else:
        eligible = require_eligible_impression(db, sheet)
        film_for_delivery(db, sheet)
        inspection = inspect_impression(eligible)
        snapshot = {'request': request, **inspection.as_json()}
        impression = inspection.impression
    db.execute('INSERT INTO handovers (request, sheet, impression, snapshot) VALUES (?, ?, ?, ?)',
               (request, sheet, impression, json_text(snapshot)))
    return snapshot
