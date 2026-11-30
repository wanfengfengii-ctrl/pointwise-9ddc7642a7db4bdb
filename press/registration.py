from issue.bundle import EditionBundle, PositionEffects
from workshop_protocol import Problem, integer_pair


def parse_measured_offset(value):
    return integer_pair(value, 'invalid_measured_offset')


def authorize_measured_offset(bundle: EditionBundle, offset) -> PositionEffects:
    for position in bundle.positions:
        if position.offset == offset:
            return position
    raise Problem('unapproved_position', 422)
