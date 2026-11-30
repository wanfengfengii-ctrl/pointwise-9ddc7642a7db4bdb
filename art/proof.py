import json

from art.layers import iter_layer_actions
from art.revisions import get_revision
from workshop_protocol import json_text


def initialize_proofs(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS proofs (
            revision TEXT PRIMARY KEY NOT NULL REFERENCES revisions(revision),
            snapshot TEXT NOT NULL
        )
    ''')


def render_blank_proof(revision):
    grid = revision.grid
    surface = [[None] * grid.width for _ in range(grid.height)]
    for action in iter_layer_actions(revision.layers):
        if action.action != 'keep':
            surface[action.y][action.x] = action.color
    return {'revision': revision.revision, 'art': revision.art,
            'grid': grid.as_json(), 'surface': surface}


def get_recorded_proof(db, revision):
    row = db.execute('SELECT snapshot FROM proofs WHERE revision = ?', (revision,)).fetchone()
    return None if row is None else json.loads(row['snapshot'])


def get_or_record_proof(db, revision):
    recorded = get_recorded_proof(db, revision)
    if recorded is not None:
        return recorded
    snapshot = render_blank_proof(get_revision(db, revision))
    db.execute('INSERT INTO proofs (revision, snapshot) VALUES (?, ?)',
               (revision, json_text(snapshot)))
    return snapshot
