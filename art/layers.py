from dataclasses import dataclass

from art.grid import validate_art_cell
from workshop_protocol import Problem, fields, label


@dataclass(frozen=True)
class LayerAction:
    x: int
    y: int
    action: str
    color: str | None


def _parse_action(value, grid):
    item = fields(value, ('x', 'y', 'action'), ('color',))
    x, y = item['x'], item['y']
    validate_art_cell(grid, x, y)
    action = item['action']
    if action == 'paint':
        color = label(item.get('color'), 'invalid_color')
        return LayerAction(x, y, action, color)
    if action not in ('clear', 'keep'):
        raise Problem('unknown_layer_action')
    if 'color' in item:
        raise Problem('unexpected_action_color')
    return LayerAction(x, y, action, None)


def parse_layers(value, grid):
    if not isinstance(value, list):
        raise Problem('invalid_layers')
    layers = []
    for raw_layer in value:
        if not isinstance(raw_layer, list):
            raise Problem('invalid_layer')
        layer = tuple(_parse_action(raw, grid) for raw in raw_layer)
        if len({(item.x, item.y) for item in layer}) != len(layer):
            raise Problem('duplicate_layer_cell')
        layers.append(layer)
    return tuple(layers)


def iter_layer_actions(layers):
    for layer in layers:
        yield from layer
