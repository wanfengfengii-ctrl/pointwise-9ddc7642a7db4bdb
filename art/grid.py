from dataclasses import dataclass

from workshop_protocol import Problem, fields


@dataclass(frozen=True)
class ArtGrid:
    width: int
    height: int

    def coordinates(self):
        for y in range(self.height):
            for x in range(self.width):
                yield x, y

    def as_json(self):
        return {'width': self.width, 'height': self.height}


def parse_art_grid(value):
    value = fields(value, ('width', 'height'))
    width, height = value['width'], value['height']
    if any(type(size) is not int or size <= 0 for size in (width, height)):
        raise Problem('invalid_grid')
    return ArtGrid(width, height)


def validate_art_cell(grid, x, y):
    if type(x) is not int or type(y) is not int:
        raise Problem('invalid_art_cell')
    if not (0 <= x < grid.width and 0 <= y < grid.height):
        raise Problem('invalid_art_cell')
