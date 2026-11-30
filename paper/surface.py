from workshop_protocol import Problem, integer_pair


BLANK_CELL = None


def parse_sheet_size(value):
    size = integer_pair(value, 'invalid_sheet_size')
    if min(size) <= 0:
        raise Problem('invalid_sheet_size')
    return size


def blank_surface(size):
    width, height = size
    return [[BLANK_CELL] * width for _ in range(height)]


def validate_surface_cells(size, cells):
    width, height = size
    for x, y, _ in cells:
        if not (0 <= x < width and 0 <= y < height):
            raise Problem('outside_paper', 422)


def replace_surface_cells(surface, cells):
    result = [row.copy() for row in surface]
    for x, y, color in cells:
        result[y][x] = color
    return result
