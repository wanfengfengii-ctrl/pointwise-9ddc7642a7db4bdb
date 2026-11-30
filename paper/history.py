import json

from workshop_protocol import json_text


def initialize_trial_history(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS trials (
            sheet TEXT NOT NULL REFERENCES sheets(sheet),
            sequence INTEGER NOT NULL CHECK (sequence > 0),
            cells TEXT NOT NULL,
            surface TEXT NOT NULL,
            PRIMARY KEY (sheet, sequence)
        )
    ''')


def _trial_record(row):
    return {'sheet': row['sheet'], 'sequence': row['sequence'],
            'cells': json.loads(row['cells']), 'surface': json.loads(row['surface'])}


def append_trial(db, sheet, cells, surface):
    sequence = db.execute('SELECT coalesce(max(sequence), 0) + 1 FROM trials WHERE sheet = ?',
                          (sheet,)).fetchone()[0]
    db.execute('INSERT INTO trials (sheet, sequence, cells, surface) VALUES (?, ?, ?, ?)',
               (sheet, sequence, json_text(cells), json_text(surface)))
    return {'sheet': sheet, 'sequence': sequence}


def get_latest_trial(db, sheet):
    row = db.execute('SELECT * FROM trials WHERE sheet = ? ORDER BY sequence DESC LIMIT 1',
                     (sheet,)).fetchone()
    return None if row is None else _trial_record(row)


def list_trials(db, sheet):
    rows = db.execute('SELECT * FROM trials WHERE sheet = ? ORDER BY sequence', (sheet,))
    return [_trial_record(row) for row in rows]
