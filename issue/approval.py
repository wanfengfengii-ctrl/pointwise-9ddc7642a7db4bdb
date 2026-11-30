from art.alignment import select_release_offsets
from art.layers import iter_layer_actions
from art.proof import get_recorded_proof
from art.revisions import get_revision
from issue.bundle import EditionBundle, PositionEffects, encode_bundle
from workshop_protocol import Problem, fields, json_text


def initialize_editions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS editions (
            number INTEGER PRIMARY KEY,
            edition TEXT NOT NULL UNIQUE,
            revision TEXT NOT NULL REFERENCES proofs(revision),
            bundle TEXT NOT NULL
        )
    ''')


def _edition_positions(revision, offsets):
    touched = {}
    for item in iter_layer_actions(revision.layers):
        if item.action != 'keep':
            touched[item.x, item.y] = item.color
    # Use the same row and column ordering at every authorized position.
    ordered = [(x, y, touched[x, y]) for x, y in revision.grid.coordinates() if (x, y) in touched]
    positions = []
    for dx, dy in offsets:
        cells = tuple((x + dx, y + dy, color) for x, y, color in ordered)
        positions.append(PositionEffects((dx, dy), cells))
    return tuple(positions)


def release_edition(db, value):
    value = fields(value, ('revision', 'offsets'))
    revision = get_revision(db, value['revision'])
    if get_recorded_proof(db, revision.revision) is None:
        raise Problem('revision_not_proofed', 409)
    offsets = select_release_offsets(revision.allowed_offsets, value['offsets'])
    positions = _edition_positions(revision, offsets)
    number = db.execute('SELECT coalesce(max(number), 0) + 1 FROM editions').fetchone()[0]
    edition = f'E{number}'
    bundle = encode_bundle(EditionBundle(edition, revision.revision, revision.art, positions))
    db.execute('INSERT INTO editions (number, edition, revision, bundle) VALUES (?, ?, ?, ?)',
               (number, edition, revision.revision, json_text(bundle)))
    return {'edition': edition, 'bundle': bundle}
