from contextlib import closing
import os

from handover.close import close_handover
from issue.intake import receive_bundle
from paper.trial import record_trial
from press.commit import complete_impression
from press.lookup import get_impression
from press.station_db import initialize_station, open_station, station_write
from transfer.alpha import accept_transfer, get_transfer_result
from transfer.beta import get_decision, receive_authorization, return_transfer, use_transfer
from transfer.model import set_context
from workshop_protocol import JsonHandler, Problem, WorkshopServer, label, run_local_service


class StationRequestHandler(JsonHandler):
    def do_GET(self):
        set_context(self.server.station_id, self.server.peer_url)
        self.respond(self._get)

    def do_POST(self):
        set_context(self.server.station_id, self.server.peer_url)
        self.respond(self._post)

    def _get(self):
        route = self.route()
        if len(route) == 2 and route[0] == 'impressions' and route[1]:
            with closing(open_station(self.server.database)) as db:
                result = get_impression(db, label(route[1]))
            if result is None:
                raise Problem('unknown_impression', 404)
            return result
        if len(route) == 2 and route[0] == 'transfers' and route[1]:
            with closing(open_station(self.server.database)) as db, station_write(db):
                return get_transfer_result(db, route[1])
        if len(route) == 2 and route[0] == 'transfer-decisions' and route[1]:
            with closing(open_station(self.server.database)) as db:
                return get_decision(db, route[1])
        raise Problem('unknown_route', 404)

    def _post(self):
        route = self.route()
        operations = {
            ('receipts',): receive_bundle,
            ('impressions',): complete_impression,
            ('handover',): close_handover,
            ('transfers',): accept_transfer,
            ('transfer-authorizations',): receive_authorization,
            ('transfer-uses',): use_transfer,
            ('transfer-returns',): return_transfer,
        }
        operation = operations.get(route)
        trial = len(route) == 3 and route[0] == 'sheets' and route[1] and route[2] == 'trials'
        if operation is None and not trial:
            raise Problem('unknown_route', 404)
        value = self.request_json()
        with closing(open_station(self.server.database)) as db, station_write(db):
            if trial:
                return record_trial(db, route[1], value)
            return operation(db, value)


class StationServer(WorkshopServer):
    def __init__(self, handler, database, port, station=None, peer=None):
        self.station_id = station if station is not None else os.environ.get('WORKSHOP_STATION_ID')
        self.peer_url = peer if peer is not None else os.environ.get('WORKSHOP_PEER_URL')
        super().__init__(handler, database, port)


def serve_station(database, *, port=0, station=None, peer=None):
    initialize_station(database)
    return StationServer(StationRequestHandler, database, port, station, peer)


if __name__ == '__main__':
    run_local_service(serve_station, '版画工坊印台和交件服务')
