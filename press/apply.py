from issue.bundle import EditionBundle
from paper.surface import replace_surface_cells, validate_surface_cells
from press.registration import authorize_measured_offset


def apply_received_effects(bundle: EditionBundle, offset, size, underprint):
    position = authorize_measured_offset(bundle, offset)
    validate_surface_cells(size, position.cells)
    return replace_surface_cells(underprint, position.cells)
