from contextlib import closing

from art.proof import get_or_record_proof, initialize_proofs
from art.revisions import initialize_revisions, register_revision
from issue.approval import initialize_editions, release_edition
from workshop_protocol import (
    JsonHandler, Problem, WorkshopServer, open_database, run_local_service, write_transaction,
)


class SourceRequestHandler(JsonHandler):
    def do_GET(self):
        self.respond(self._get)

    def do_POST(self):
        self.respond(self._post)

    def _get(self):
        route = self.route()
        if len(route) != 2 or route[0] != 'proofs' or not route[1]:
            raise Problem('unknown_route', 404)
        with closing(open_database(self.server.database)) as db, write_transaction(db):
            return get_or_record_proof(db, route[1])

    def _post(self):
        operations = {('revisions',): register_revision, ('editions',): release_edition}
        operation = operations.get(self.route())
        if operation is None:
            raise Problem('unknown_route', 404)
        value = self.request_json()
        with closing(open_database(self.server.database)) as db, write_transaction(db):
            return operation(db, value)


def serve_source(database, *, port=0):
    with closing(open_database(database)) as db, write_transaction(db):
        initialize_revisions(db)
        initialize_proofs(db)
        initialize_editions(db)
    return WorkshopServer(SourceRequestHandler, database, port)


if __name__ == '__main__':
    run_local_service(serve_source, '版画工坊发行服务')
