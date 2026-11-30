import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from demo import running
from handover.lookup import get_closed_handover
from issue.source_http import serve_source
from paper.history import list_trials
from paper.register import get_sheet
from press.station_db import open_station
from press.station_http import serve_station


BLUE = [[0, 0, '蓝'], [1, 0, '蓝']]
OFFSETS = [[0, 0], [1, 0]]


def clear(x=0, y=0):
    return {'x': x, 'y': y, 'action': 'clear'}


def paint(color, x=0, y=0):
    return {'x': x, 'y': y, 'action': 'paint', 'color': color}


class WorkshopCase(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory(prefix='print-workshop-test-')))
        self.source_db = directory / 'source.sqlite3'
        self.station_db = directory / 'station.sqlite3'
        self.source_stack = self.enterContext(ExitStack())
        self.station_stack = self.enterContext(ExitStack())
        self.source = self.source_stack.enter_context(running(serve_source, self.source_db))
        self.station = self.station_stack.enter_context(running(serve_station, self.station_db))

    def stop_source(self):
        self.source_stack.close()
        self.source = None

    def reopen_source(self):
        self.stop_source()
        self.source = self.source_stack.enter_context(running(serve_source, self.source_db))

    def reopen_station(self):
        self.station_stack.close()
        self.station = self.station_stack.enter_context(running(serve_station, self.station_db))

    def expect(self, response, status=200, error=None):
        actual_status, body = response
        self.assertEqual(actual_status, status, body)
        if error is not None:
            self.assertEqual(body, {'error': error})
        return body

    def drawing(self, layers, *, art='窗花', offsets=None, size=(3, 1)):
        return {'art': art, 'grid': {'width': size[0], 'height': size[1]}, 'layers': layers,
                'allowed_offsets': OFFSETS if offsets is None else offsets}

    def register(self, layers, **kwargs):
        return self.expect(self.source.post('/revisions', self.drawing(layers, **kwargs)))['revision']

    def proof(self, revision):
        return self.expect(self.source.get(f'/proofs/{revision}'))

    def release(self, revision, offsets=None):
        return self.expect(self.source.post('/editions', {
            'revision': revision, 'offsets': OFFSETS if offsets is None else offsets,
        }))

    def prepared(self, layers, **kwargs):
        revision = self.register(layers, **kwargs)
        return self.proof(revision), self.release(revision, kwargs.get('offsets'))

    def receive(self, issued):
        return self.expect(self.station.post('/receipts', {'bundle': issued['bundle']}))

    def setup_press(self, layers):
        _, issued = self.prepared(layers)
        receipt = self.receive(issued)['receipt']
        self.stop_source()
        return receipt

    def post_trial(self, sheet, cells=None, size=(3, 1)):
        return self.station.post(f'/sheets/{quote(sheet, safe="")}/trials', {
            'size': list(size), 'cells': BLUE if cells is None else cells,
        })

    def trial(self, sheet, cells=None, size=(3, 1)):
        return self.expect(self.post_trial(sheet, cells, size))

    def post_impression(self, request, receipt, sheet, offset=(0, 0)):
        return self.station.post('/impressions', {
            'request': request, 'receipt': receipt, 'sheet': sheet, 'offset': list(offset),
        })

    def print_sheet(self, request, receipt, sheet, offset=(0, 0)):
        return self.expect(self.post_impression(request, receipt, sheet, offset))

    def lookup(self, request):
        return self.station.get(f'/impressions/{quote(request, safe="")}')

    def post_handover(self, request, sheet):
        return self.station.post('/handover', {'request': request, 'sheet': sheet})

    def paper_state(self, sheet):
        with closing(open_station(self.station_db)) as db:
            return get_sheet(db, sheet), list_trials(db, sheet)

    def delivery_state(self, request):
        with closing(open_station(self.station_db)) as db:
            return get_closed_handover(db, request)
