"""甲台载膜移交：受理即暂扣、向乙台转发授权并按乙台终局复核。"""
import json

from transfer.film import (
    AVAILABLE, CONSUMED, HELD, get_film_state, require_film_available_for_transfer,
    set_film_state,
)
from transfer.model import (
    FINAL_STATES, PENDING_STATE, PeerUnavailable, band_colors, call_peer, parse_band,
    peer_url, quote_segment, station_id,
)
from workshop_protocol import Pending, Problem, fields, json_text, label
from press.lookup import get_impression


def initialize_transfers(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS transfers (
            request TEXT PRIMARY KEY NOT NULL,
            impression TEXT NOT NULL,
            film TEXT NOT NULL UNIQUE,
            row INTEGER NOT NULL,
            start INTEGER NOT NULL,
            end INTEGER NOT NULL,
            receiver TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('pending', 'used', 'returned')),
            body TEXT NOT NULL,
            decision TEXT
        )
    ''')


def get_transfer(db, request):
    row = db.execute('SELECT * FROM transfers WHERE request = ?', (request,)).fetchone()
    if row is None:
        return None
    return {'request': row['request'], 'impression': row['impression'], 'film': row['film'],
            'row': row['row'], 'start': row['start'], 'end': row['end'],
            'receiver': row['receiver'], 'state': row['state'],
            'body': json.loads(row['body']),
            'decision': None if row['decision'] is None else json.loads(row['decision'])}


def _canonical(impression, row, start, end, receiver):
    return {'impression': impression, 'row': row, 'start': start, 'end': end,
            'receiver': receiver}


def _pending(request):
    return Pending({'transfer': request, 'state': PENDING_STATE})


def _delivered_film(db, film):
    return db.execute('SELECT 1 FROM handovers WHERE sheet = ?', (film,)).fetchone() is not None


def accept_transfer(db, value):
    value = fields(value, ('request', 'impression', 'row', 'start', 'end', 'receiver'))
    request = label(value['request'])
    impression_id = label(value['impression'])
    receiver = label(value['receiver'])
    row, start, end = _band(value)
    existing = get_transfer(db, request)
    if existing is not None:
        if _canonical(existing['impression'], existing['row'], existing['start'],
                      existing['end'], existing['receiver']) != _canonical(
                          impression_id, row, start, end, receiver):
            raise Problem('transfer_request_conflict', 409)
        if existing['state'] in FINAL_STATES:
            return existing['decision']
        return _reconcile(db, existing, strict=True)
    return _accept_new(db, request, impression_id, receiver, row, start, end)


def _band(value):
    return parse_band([value['row'], value['start'], value['end']])


def _accept_new(db, request, impression_id, receiver, row, start, end):
    impression = get_impression(db, impression_id)
    if impression is None:
        raise Problem('unknown_impression', 404)
    film = impression['sheet']
    if db.execute('SELECT 1 FROM transfers WHERE film = ?', (film,)).fetchone() is not None:
        raise Problem('film_already_transferred', 409)
    require_film_available_for_transfer(db, film)
    if _delivered_film(db, film):
        raise Problem('film_delivered', 409)
    surface = impression['surface']
    colors = band_colors(surface, row, start, end)
    body = {
        'transfer': request,
        'source': station_id() or 'unknown',
        'receiver': receiver,
        'film': film,
        'impression': impression_id,
        'row': row,
        'start': start,
        'end': end,
        'band': colors,
        'hold': False,
    }
    db.execute('''
        INSERT INTO transfers
            (request, impression, film, row, start, end, receiver, state, body, decision)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL)
    ''', (request, impression_id, film, row, start, end, receiver, json_text(body)))
    set_film_state(db, film, HELD, request)
    record = get_transfer(db, request)
    return _reconcile(db, record, strict=True)


def _adopt(db, record, decision):
    if not isinstance(decision, dict) or decision.get('state') not in FINAL_STATES:
        raise Problem('invalid_peer_decision')
    if decision.get('transfer') != record['request']:
        raise Problem('invalid_peer_decision')
    stored = record['decision']
    if record['state'] in FINAL_STATES:
        if stored != decision:
            raise Problem('terminal_conflict', 409)
        return stored
    state = decision['state']
    db.execute('UPDATE transfers SET state = ?, decision = ? WHERE request = ?',
               (state, json_text(decision), record['request']))
    if state == 'used':
        set_film_state(db, record['film'], CONSUMED, record['request'])
    else:
        set_film_state(db, record['film'], AVAILABLE, record['request'])
    return decision


def _reconcile(db, record, strict=False):
    base = peer_url()
    if not base:
        return _pending(record['request'])
    path = f'/transfer-decisions/{quote_segment(record["request"])}'
    try:
        status, body = call_peer(base, 'GET', path)
    except PeerUnavailable:
        return _pending(record['request'])
    if status == 200 and isinstance(body, dict):
        return _adopt(db, record, body)
    if status == 202:
        return _pending(record['request'])
    if status != 404:
        return _pending(record['request'])
    # The peer may have missed the authorization; re-offer it verbatim.
    try:
        status, body = call_peer(base, 'POST', '/transfer-authorizations', record['body'])
    except PeerUnavailable:
        return _pending(record['request'])
    if status == 200 and isinstance(body, dict):
        return _adopt(db, record, body)
    if status == 202:
        return _pending(record['request'])
    if 400 <= status < 500:
        code = body.get('error') if isinstance(body, dict) else None
        raise Problem(code if isinstance(code, str) and code else 'peer_rejected_authorization',
                      status)
    return _pending(record['request'])


def get_transfer_result(db, request):
    record = get_transfer(db, label(request))
    if record is None:
        raise Problem('unknown_transfer', 404)
    if record['state'] in FINAL_STATES:
        return record['decision']
    return _reconcile(db, record)


def film_for_delivery(db, sheet):
    """Ordinary handover gate for an impression film at this station."""
    state = get_film_state(db, sheet)
    if state is None:
        return None
    if state['status'] == HELD:
        record = get_transfer(db, state['transfer'])
        if record is not None:
            _reconcile(db, record)
            state = get_film_state(db, sheet)
    if state['status'] == CONSUMED:
        raise Problem('film_consumed', 409)
    if state['status'] == HELD:
        raise Problem('film_withheld', 409)
    return state
