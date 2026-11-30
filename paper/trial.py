from paper.history import append_trial
from paper.register import register_sheet, save_trial_surface
from paper.surface import parse_sheet_size, replace_surface_cells, validate_surface_cells
from workshop_protocol import Problem, fields, label, read_cells


def record_trial(db, sheet, value):
    label(sheet)
    value = fields(value, ('size', 'cells'))
    size = parse_sheet_size(value['size'])
    cells = read_cells(value['cells'])
    validate_surface_cells(size, cells)
    current = register_sheet(db, sheet, size)
    if current['impression'] is not None or current['sealed_by'] is not None:
        raise Problem('sheet_sealed', 409)
    surface = replace_surface_cells(current['surface'], cells)
    trial = append_trial(db, sheet, cells, surface)
    save_trial_surface(db, sheet, surface)
    return {'sheet': sheet, 'size': list(size), 'surface': surface, 'trial': trial}
