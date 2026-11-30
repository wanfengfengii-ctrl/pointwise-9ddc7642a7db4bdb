from issue.receipts import get_received_bundle
from paper.history import get_latest_trial
from paper.register import get_sheet, seal_printed_sheet
from press.apply import apply_received_effects
from press.lookup import get_impression
from press.registration import parse_measured_offset
from workshop_protocol import Problem, fields, json_text, label


def initialize_impressions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS impressions (
            request TEXT PRIMARY KEY NOT NULL,
            sheet TEXT NOT NULL UNIQUE REFERENCES sheets(sheet),
            receipt TEXT NOT NULL REFERENCES receipts(receipt),
            trial_sequence INTEGER NOT NULL,
            snapshot TEXT NOT NULL,
            FOREIGN KEY (sheet, trial_sequence) REFERENCES trials(sheet, sequence)
        )
    ''')


def complete_impression(db, value):
    value = fields(value, ('request', 'receipt', 'sheet', 'offset'))
    request = label(value['request'])
    receipt = label(value['receipt'])
    sheet = label(value['sheet'])
    offset = parse_measured_offset(value['offset'])

    previous = get_impression(db, request)
    if previous is not None:
        previous_input = (previous['receipt'], previous['sheet'], tuple(previous['offset']))
        if previous_input != (receipt, sheet, offset):
            raise Problem('impression_request_conflict', 409)
        return previous

    bundle = get_received_bundle(db, receipt)
    paper = get_sheet(db, sheet)
    if paper is None:
        raise Problem('unknown_sheet', 404)
    if paper['impression'] is not None or paper['sealed_by'] is not None:
        raise Problem('sheet_sealed', 409)
    trial = get_latest_trial(db, sheet)
    if trial is None:
        raise Problem('sheet_without_trial', 409)
    surface = apply_received_effects(bundle, offset, paper['size'], paper['surface'])
    result = {
        'request': request,
        'sheet': sheet,
        'receipt': receipt,
        'edition': bundle.edition,
        'revision': bundle.revision,
        'art': bundle.art,
        'offset': list(offset),
        'size': paper['size'],
        'surface': surface,
        'trial': {'sheet': sheet, 'sequence': trial['sequence']},
    }
    seal_printed_sheet(db, sheet, surface, request)
    db.execute('''
        INSERT INTO impressions (request, sheet, receipt, trial_sequence, snapshot)
        VALUES (?, ?, ?, ?, ?)
    ''', (request, sheet, receipt, trial['sequence'], json_text(result)))
    return result
