"""乙台：收妥授权、在未封接收纸上首转或交回未用授权，并签出接收纸。"""
import json

from paper.register import get_sheet, seal_transferred_sheet
from transfer.model import FINAL_STATES, PENDING_STATE, parse_band, parse_point, station_id
from workshop_protocol import Pending, Problem, fields, json_text, label


USED = 'used'
RETURNED = 'returned'


def initialize_transfers_receiver(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS authorizations (
            transfer TEXT PRIMARY KEY NOT NULL,
            source TEXT NOT NULL,
            receiver TEXT NOT NULL,
            film TEXT NOT NULL,
            impression TEXT NOT NULL,
            row INTEGER NOT NULL,
            start INTEGER NOT NULL,
            end INTEGER NOT NULL,
            band TEXT NOT NULL,
            granted INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL CHECK (state IN ('granted', 'used', 'returned'))
        )
    ''')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(authorizations)')}
    if 'granted' not in columns:
        db.execute('ALTER TABLE authorizations ADD COLUMN granted INTEGER NOT NULL DEFAULT 1')
    db.execute('''
        CREATE TABLE IF NOT EXISTS transfer_actions (
            request TEXT PRIMARY KEY NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('use', 'return')),
            transfer TEXT NOT NULL,
            params TEXT NOT NULL,
            decision TEXT
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS transfer_seals (
            sheet TEXT PRIMARY KEY NOT NULL REFERENCES sheets(sheet),
            transfer TEXT NOT NULL,
            use_request TEXT NOT NULL,
            snapshot TEXT NOT NULL
        )
    ''')


def _authorization(db, transfer):
    row = db.execute('SELECT * FROM authorizations WHERE transfer = ?', (transfer,)).fetchone()
    if row is None:
        return None
    return {'transfer': row['transfer'], 'source': row['source'], 'receiver': row['receiver'],
            'film': row['film'], 'impression': row['impression'], 'row': row['row'],
            'start': row['start'], 'end': row['end'], 'band': json.loads(row['band']),
            'granted': bool(row['granted']), 'state': row['state']}


def _action(db, request):
    row = db.execute('SELECT * FROM transfer_actions WHERE request = ?', (request,)).fetchone()
    if row is None:
        return None
    return {'request': row['request'], 'kind': row['kind'], 'transfer': row['transfer'],
            'params': json.loads(row['params']),
            'decision': None if row['decision'] is None else json.loads(row['decision'])}


def _terminal_decision(db, transfer):
    row = db.execute('''
        SELECT decision FROM transfer_actions
        WHERE transfer = ? AND decision IS NOT NULL LIMIT 1
    ''', (transfer,)).fetchone()
    return None if row is None else json.loads(row['decision'])


def _pending(transfer):
    return Pending({'transfer': transfer, 'state': PENDING_STATE})


def receive_authorization(db, value):
    value = fields(value, ('transfer', 'source', 'receiver', 'film', 'impression',
                           'row', 'start', 'end', 'band'), ('hold',))
    transfer = label(value['transfer'])
    source = label(value['source'])
    receiver = label(value['receiver'])
    film = label(value['film'])
    impression = label(value['impression'])
    row, start, end = parse_band([value['row'], value['start'], value['end']])
    band = value['band']
    if not isinstance(band, list) or len(band) != end - start:
        raise Problem('invalid_band')
    for color in band:
        if color is not None:
            label(color, 'invalid_color')
    hold = value.get('hold', True)
    if type(hold) is not bool:
        raise Problem('invalid_fields')
    granted = 0 if hold else 1
    if station_id() is not None and receiver != station_id():
        raise Problem('wrong_receiver', 409)
    existing = _authorization(db, transfer)
    binding = {'source': source, 'receiver': receiver, 'film': film, 'impression': impression,
               'row': row, 'start': start, 'end': end, 'band': band}
    if existing is not None:
        old = {key: existing[key] for key in binding}
        if old != binding:
            raise Problem('transfer_request_conflict', 409)
        if existing['state'] == USED:
            return _terminal_decision(db, transfer)
        if existing['state'] == RETURNED:
            return _terminal_decision(db, transfer)
        if granted and not existing['granted']:
            # The collecting station later releases the film for offline use.
            db.execute('UPDATE authorizations SET granted = 1 WHERE transfer = ?', (transfer,))
        return _pending(transfer)
    db.execute('''
        INSERT INTO authorizations
            (transfer, source, receiver, film, impression, row, start, end, band, granted, state)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'granted')
    ''', (transfer, source, receiver, film, impression, row, start, end, json_text(band), granted))
    return _pending(transfer)


def _params_match(action, kind, transfer, params):
    return action['kind'] == kind and action['transfer'] == transfer and action['params'] == params


def _replay(action):
    if action['decision'] is None:
        return _pending(action['transfer'])
    return action['decision']


def use_transfer(db, value):
    value = fields(value, ('request', 'transfer', 'sheet', 'at'))
    request = label(value['request'])
    transfer = label(value['transfer'])
    sheet = label(value['sheet'])
    at = parse_point(value['at'])
    params = {'transfer': transfer, 'sheet': sheet, 'at': list(at)}
    previous = _action(db, request)
    if previous is not None:
        if not _params_match(previous, 'use', transfer, params):
            raise Problem('transfer_request_conflict', 409)
        return _replay(previous)
    authorization = _authorization(db, transfer)
    if authorization is None:
        raise Problem('unknown_transfer', 404)
    if authorization['state'] == RETURNED:
        raise Problem('transfer_returned', 409)
    if authorization['state'] == USED:
        raise Problem('transfer_used', 409)
    if not authorization['granted']:
        # Only pre-collected: no offline film-use right has been granted yet.
        raise Problem('transfer_precollected', 409)
    other = db.execute('SELECT 1 FROM transfer_actions WHERE transfer = ? LIMIT 1',
                       (transfer,)).fetchone()
    if other is not None:
        raise Problem('transfer_request_conflict', 409)
    paper = get_sheet(db, sheet)
    if paper is None:
        raise Problem('unknown_sheet', 404)
    if paper['impression'] is not None or paper['sealed_by'] is not None:
        raise Problem('sheet_sealed', 409)
    row, start, end = authorization['row'], authorization['start'], authorization['end']
    width = end - start
    x, y = at
    paper_width, paper_height = paper['size']
    if x < 0 or y < 0 or y >= paper_height or x + width > paper_width:
        raise Problem('outside_paper', 422)
    colors = authorization['band']
    surface = [line.copy() for line in paper['surface']]
    cells = []
    for index, color in enumerate(colors):
        target_x, target_y = x + index, y
        if color is not None:
            surface[target_y][target_x] = color
            cells.append({'from': [start + index, row], 'to': [target_x, target_y],
                          'color': color})
    decision = {
        'request': request,
        'transfer': transfer,
        'state': USED,
        'source': authorization['source'],
        'receiver': authorization['receiver'],
        'film': authorization['film'],
        'impression': authorization['impression'],
        'row': row,
        'start': start,
        'end': end,
        'sheet': sheet,
        'at': [x, y],
        'surface': surface,
        'cells': cells,
    }
    _seal_sheet(db, sheet, transfer, request, decision, surface)
    db.execute('UPDATE authorizations SET state = ? WHERE transfer = ?', (USED, transfer))
    db.execute('INSERT INTO transfer_actions (request, kind, transfer, params, decision) '
               'VALUES (?, ?, ?, ?, ?)',
               (request, 'use', transfer, json_text(params), json_text(decision)))
    return decision


def return_transfer(db, value):
    value = fields(value, ('request', 'transfer'))
    request = label(value['request'])
    transfer = label(value['transfer'])
    params = {'transfer': transfer}
    previous = _action(db, request)
    if previous is not None:
        if not _params_match(previous, 'return', transfer, params):
            raise Problem('transfer_request_conflict', 409)
        return _replay(previous)
    authorization = _authorization(db, transfer)
    if authorization is None:
        raise Problem('unknown_transfer', 404)
    if authorization['state'] == USED:
        raise Problem('transfer_used', 409)
    if authorization['state'] == RETURNED:
        raise Problem('transfer_returned', 409)
    if not authorization['granted']:
        raise Problem('transfer_precollected', 409)
    other = db.execute('SELECT 1 FROM transfer_actions WHERE transfer = ? LIMIT 1',
                       (transfer,)).fetchone()
    if other is not None:
        raise Problem('transfer_request_conflict', 409)
    decision = {
        'request': request,
        'transfer': transfer,
        'state': RETURNED,
        'source': authorization['source'],
        'receiver': authorization['receiver'],
        'film': authorization['film'],
        'impression': authorization['impression'],
        'row': authorization['row'],
        'start': authorization['start'],
        'end': authorization['end'],
    }
    db.execute('UPDATE authorizations SET state = ? WHERE transfer = ?', (RETURNED, transfer))
    db.execute('INSERT INTO transfer_actions (request, kind, transfer, params, decision) '
               'VALUES (?, ?, ?, ?, ?)',
               (request, 'return', transfer, json_text(params), json_text(decision)))
    return decision


def get_decision(db, transfer):
    label(transfer)
    authorization = _authorization(db, transfer)
    if authorization is None:
        raise Problem('unknown_transfer', 404)
    if authorization['state'] in FINAL_STATES:
        decision = _terminal_decision(db, transfer)
        if decision is None:
            return _pending(transfer)
        return decision
    return _pending(transfer)


def _seal(db, sheet):
    row = db.execute('SELECT snapshot FROM transfer_seals WHERE sheet = ?', (sheet,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def get_transfer_use_for_sheet(db, sheet):
    return _seal(db, sheet)


def _seal_sheet(db, sheet, transfer, request, decision, surface):
    seal_transferred_sheet(db, sheet, surface, transfer)
    db.execute('INSERT INTO transfer_seals (sheet, transfer, use_request, snapshot) '
               'VALUES (?, ?, ?, ?)', (sheet, transfer, request, json_text(decision)))
