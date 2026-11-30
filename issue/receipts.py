import json

from issue.bundle import decode_bundle
from workshop_protocol import Problem, json_text


def initialize_receipts(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS receipts (
            number INTEGER PRIMARY KEY,
            receipt TEXT NOT NULL UNIQUE,
            edition TEXT NOT NULL UNIQUE,
            bundle TEXT NOT NULL
        )
    ''')


def save_receipt(db, edition, envelope):
    number = db.execute('SELECT coalesce(max(number), 0) + 1 FROM receipts').fetchone()[0]
    receipt = f'C{number}'
    db.execute('INSERT INTO receipts (number, receipt, edition, bundle) VALUES (?, ?, ?, ?)',
               (number, receipt, edition, json_text(envelope)))
    return receipt


def find_receipt_by_edition(db, edition):
    row = db.execute('SELECT receipt, bundle FROM receipts WHERE edition = ?',
                     (edition,)).fetchone()
    if row is None:
        return None
    return {'receipt': row['receipt'], 'bundle': json.loads(row['bundle'])}


def get_received_bundle(db, receipt):
    row = db.execute('SELECT bundle FROM receipts WHERE receipt = ?', (receipt,)).fetchone()
    if row is None:
        raise Problem('unknown_receipt', 404)
    return decode_bundle(json.loads(row['bundle']))
