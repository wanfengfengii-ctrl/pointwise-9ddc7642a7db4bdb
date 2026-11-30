import argparse
import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote


class Problem(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


class Pending:
    """A successful result that is not final yet and must be reported as 202."""

    def __init__(self, body):
        self.body = body


def fields(value, required, optional=()):
    if not isinstance(value, dict):
        raise Problem('invalid_fields')
    required = set(required)
    if required - value.keys() or value.keys() - (required | set(optional)):
        raise Problem('invalid_fields')
    return value


def label(value, error='invalid_identifier'):
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise Problem(error)
    return value


def integer_pair(value, error):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(error)
    if any(type(number) is not int for number in value):
        raise Problem(error)
    return tuple(value)


def read_cells(value, error='invalid_cells'):
    if not isinstance(value, list):
        raise Problem(error)
    cells = []
    seen = set()
    for cell in value:
        if not isinstance(cell, list) or len(cell) != 3:
            raise Problem(error)
        x, y = integer_pair(cell[:2], error)
        color = cell[2]
        if color is not None:
            label(color, error)
        if (x, y) in seen:
            raise Problem(error)
        seen.add((x, y))
        cells.append((x, y, color))
    return tuple(cells)


def json_text(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(',', ':'))


def open_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def write_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Problem('duplicate_json_key')
        result[key] = value
    return result


def _reject_constant(_):
    raise Problem('invalid_json')


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Local callers get structured errors in the response.
        return

    def route(self):
        path = self.path.partition('?')[0]
        if not path.startswith('/'):
            raise Problem('unknown_route', 404)
        try:
            return tuple(unquote(part, errors='strict') for part in path[1:].split('/'))
        except UnicodeError as error:
            raise Problem('invalid_path') from error

    def request_json(self):
        raw_length = self.headers.get('Content-Length', '')
        if not raw_length.isascii() or not raw_length.isdecimal():
            raise Problem('invalid_content_length')
        try:
            length = int(raw_length)
            if length <= 0 or length > 2**31 - 1:
                raise Problem('invalid_content_length')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise Problem('incomplete_json')
            return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                              parse_constant=_reject_constant)
        except (ValueError, RecursionError) as error:
            raise Problem('invalid_json') from error

    def respond(self, operation):
        try:
            result = operation()
        except Problem as error:
            status, result = error.status, {'error': error.code}
        except sqlite3.Error:
            status, result = 500, {'error': 'storage_failure'}
        else:
            if isinstance(result, Pending):
                status, result = 202, result.body
            else:
                status = 200
        data = json_text(result).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class WorkshopServer(ThreadingHTTPServer):
    def __init__(self, handler, database, port):
        self.database = database
        super().__init__(('127.0.0.1', port), handler)


def run_local_service(factory, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    with factory(args.db, port=args.port) as server:
        print(json_text({'host': '127.0.0.1', 'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
