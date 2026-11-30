from paper.register import get_sheet
from press.lookup import find_completed_impression_for_sheet
from workshop_protocol import Problem


def require_eligible_impression(db, sheet):
    paper = get_sheet(db, sheet)
    if paper is None:
        raise Problem('unknown_sheet', 404)
    impression = find_completed_impression_for_sheet(db, sheet)
    if (impression is None or impression['sheet'] != sheet
            or paper['impression'] != impression['request']):
        raise Problem('sheet_not_impressed', 409)
    return impression
