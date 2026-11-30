import json

from paper.surface import blank_surface
from workshop_protocol import Problem, json_text


def initialize_sheets(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS sheets (
            sheet TEXT PRIMARY KEY NOT NULL,
            width INTEGER NOT NULL CHECK (width > 0),
            height INTEGER NOT NULL CHECK (height > 0),
            surface TEXT NOT NULL,
            impression TEXT UNIQUE REFERENCES impressions(request) DEFERRABLE INITIALLY DEFERRED,
            sealed_by TEXT
        )
    ''')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(sheets)')}
    if 'sealed_by' not in columns:
        db.execute('ALTER TABLE sheets ADD COLUMN sealed_by TEXT')


def get_sheet(db, sheet):
    row = db.execute('SELECT * FROM sheets WHERE sheet = ?', (sheet,)).fetchone()
    if row is None:
        return None
    return {'sheet': row['sheet'], 'size': [row['width'], row['height']],
            'surface': json.loads(row['surface']), 'impression': row['impression'],
            'sealed_by': row['sealed_by']}


def register_sheet(db, sheet, size):
    existing = get_sheet(db, sheet)
    if existing is not None:
        if existing['size'] != list(size):
            raise Problem('sheet_size_conflict', 409)
        return existing
    surface = blank_surface(size)
    db.execute('INSERT INTO sheets (sheet, width, height, surface) VALUES (?, ?, ?, ?)',
               (sheet, *size, json_text(surface)))
    return {'sheet': sheet, 'size': list(size), 'surface': surface, 'impression': None,
            'sealed_by': None}


def save_trial_surface(db, sheet, surface):
    cursor = db.execute('''
        UPDATE sheets SET surface = ? WHERE sheet = ? AND impression IS NULL AND sealed_by IS NULL
    ''', (json_text(surface), sheet))
    if cursor.rowcount != 1:
        raise Problem('sheet_sealed', 409)


def seal_printed_sheet(db, sheet, surface, request):
    cursor = db.execute('''
        UPDATE sheets SET surface = ?, impression = ?
        WHERE sheet = ? AND impression IS NULL AND sealed_by IS NULL
    ''', (json_text(surface), request, sheet))
    if cursor.rowcount != 1:
        raise Problem('sheet_sealed', 409)


def seal_transferred_sheet(db, sheet, surface, transfer):
    cursor = db.execute('''
        UPDATE sheets SET surface = ?, sealed_by = ?
        WHERE sheet = ? AND impression IS NULL AND sealed_by IS NULL
    ''', (json_text(surface), transfer, sheet))
    if cursor.rowcount != 1:
        raise Problem('sheet_sealed', 409)
