import hashlib
from dataclasses import dataclass

from workshop_protocol import Problem, fields, integer_pair, json_text, label, read_cells


@dataclass(frozen=True)
class PositionEffects:
    offset: tuple[int, int]
    cells: tuple[tuple[int, int, str | None], ...]

    def as_json(self):
        return {'offset': list(self.offset), 'cells': [list(cell) for cell in self.cells]}


@dataclass(frozen=True)
class EditionBundle:
    edition: str
    revision: str
    art: str
    positions: tuple[PositionEffects, ...]


def bundle_fingerprint(unsigned_envelope):
    return hashlib.sha256(json_text(unsigned_envelope).encode('utf-8')).hexdigest()


def encode_bundle(bundle):
    envelope = {
        'version': 1,
        'edition': bundle.edition,
        'body': {
            'revision': bundle.revision,
            'art': bundle.art,
            'positions': [position.as_json() for position in bundle.positions],
        },
    }
    return {**envelope, 'fingerprint': bundle_fingerprint(envelope)}


def _read_positions(value):
    if not isinstance(value, list) or not value:
        raise Problem('invalid_bundle_positions')
    positions = []
    last = None
    for raw in value:
        position = fields(raw, ('offset', 'cells'))
        offset = integer_pair(position['offset'], 'invalid_bundle_positions')
        if last is not None and offset <= last:
            raise Problem('invalid_bundle_positions')
        last = offset
        cells = read_cells(position['cells'], 'invalid_bundle_cells')
        if list(cells) != sorted(cells, key=lambda cell: (cell[1], cell[0])):
            raise Problem('invalid_bundle_cells')
        positions.append(PositionEffects(offset, cells))
    return tuple(positions)


def decode_bundle(value):
    envelope = fields(value, ('version', 'edition', 'body', 'fingerprint'))
    if type(envelope['version']) is not int or envelope['version'] != 1:
        raise Problem('unknown_bundle_version')
    edition = label(envelope['edition'])
    body = fields(envelope['body'], ('revision', 'art', 'positions'))
    revision = label(body['revision'])
    art = label(body['art'])
    positions = _read_positions(body['positions'])
    unsigned = {key: envelope[key] for key in ('version', 'edition', 'body')}
    if envelope['fingerprint'] != bundle_fingerprint(unsigned):
        raise Problem('bad_bundle_fingerprint')
    return EditionBundle(edition, revision, art, positions)
