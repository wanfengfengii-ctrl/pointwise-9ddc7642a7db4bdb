from workshop_protocol import Problem, integer_pair


def parse_allowed_offsets(value):
    if not isinstance(value, list) or not value:
        raise Problem('invalid_offsets')
    offsets = tuple(integer_pair(item, 'invalid_offsets') for item in value)
    if len(set(offsets)) != len(offsets):
        raise Problem('duplicate_offset')
    return tuple(sorted(offsets))


def select_release_offsets(allowed, value):
    offsets = parse_allowed_offsets(value)
    if not set(offsets).issubset(allowed):
        raise Problem('unapproved_release_position', 422)
    return offsets
