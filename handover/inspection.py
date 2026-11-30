from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class InspectionRecord:
    sheet: str
    impression: str
    receipt: str
    edition: str
    revision: str
    art: str
    offset: list[int]
    size: list[int]
    surface: list[list[str | None]]
    trial: dict

    def as_json(self):
        return asdict(self)


def inspect_impression(impression):
    return InspectionRecord(
        sheet=impression['sheet'],
        impression=impression['request'],
        receipt=impression['receipt'],
        edition=impression['edition'],
        revision=impression['revision'],
        art=impression['art'],
        offset=impression['offset'],
        size=impression['size'],
        surface=impression['surface'],
        trial=impression['trial'],
    )
