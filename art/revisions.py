import json
from dataclasses import dataclass

from art.alignment import parse_allowed_offsets
from art.grid import ArtGrid, parse_art_grid
from art.layers import LayerAction, parse_layers
from workshop_protocol import Problem, fields, json_text, label


@dataclass(frozen=True)
class Revision:
    revision: str
    art: str
    grid: ArtGrid
    layers: tuple[tuple[LayerAction, ...], ...]
    allowed_offsets: tuple[tuple[int, int], ...]


def initialize_revisions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS revisions (
            number INTEGER PRIMARY KEY,
            revision TEXT NOT NULL UNIQUE,
            art TEXT NOT NULL,
            specification TEXT NOT NULL
        )
    ''')


def _parse_specification(value):
    value = fields(value, ('art', 'grid', 'layers', 'allowed_offsets'))
    art = label(value['art'])
    grid = parse_art_grid(value['grid'])
    layers = parse_layers(value['layers'], grid)
    offsets = parse_allowed_offsets(value['allowed_offsets'])
    return art, grid, layers, offsets


def register_revision(db, value):
    art, grid, _, offsets = _parse_specification(value)
    number = db.execute('SELECT coalesce(max(number), 0) + 1 FROM revisions').fetchone()[0]
    revision = f'R{number}'
    db.execute('INSERT INTO revisions (number, revision, art, specification) VALUES (?, ?, ?, ?)',
               (number, revision, art, json_text(value)))
    return {'revision': revision, 'art': art, 'grid': grid.as_json(),
            'allowed_offsets': [list(offset) for offset in offsets]}


def get_revision(db, revision):
    label(revision)
    row = db.execute('SELECT specification FROM revisions WHERE revision = ?',
                     (revision,)).fetchone()
    if row is None:
        raise Problem('unknown_revision', 404)
    art, grid, layers, offsets = _parse_specification(json.loads(row['specification']))
    return Revision(revision, art, grid, layers, offsets)
