import json
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from issue.source_http import serve_source
from press.station_http import serve_station


class Client:
    def __init__(self, port):
        self.port = port

    def request(self, method, route, value=None):
        data = None if value is None else json.dumps(value).encode('utf-8')
        with closing(HTTPConnection('127.0.0.1', self.port, timeout=5)) as connection:
            connection.request(method, route, body=data, headers={'Content-Type': 'application/json'})
            with connection.getresponse() as response:
                return response.status, json.load(response)

    def get(self, route):
        return self.request('GET', route)

    def post(self, route, value):
        return self.request('POST', route, value)


@contextmanager
def running(factory, database):
    with factory(database) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def success(response):
    status, value = response
    if status != 200:
        raise AssertionError(f'HTTP {status}: {value}')
    return value


def check_equal(actual, expected, label):
    if actual != expected:
        raise AssertionError(f'{label}: expected {expected!r}, got {actual!r}')


def run_day(directory):
    source_db = directory / 'source.sqlite3'
    station_db = directory / 'station.sqlite3'
    drawing = {'art': '街巷窗花', 'grid': {'width': 3, 'height': 1},
               'layers': [[{'x': 0, 'y': 0, 'action': 'clear'}]],
               'allowed_offsets': [[0, 0], [1, 0]]}
    paper_trial = {'size': [3, 1], 'cells': [[0, 0, '蓝'], [1, 0, '蓝']]}
    measurements = {'I0': ('S0', [0, 0]), 'I1': ('S1', [1, 0])}
    with running(serve_station, station_db) as station:
        with running(serve_source, source_db) as source:
            revision = success(source.post('/revisions', drawing))['revision']
            proof = success(source.get(f'/proofs/{revision}'))
            check_equal(proof['surface'], [[None, None, None]], 'BLANK_PROOF')
            issued = success(source.post('/editions', {'revision': revision, 'offsets': [[0, 0], [1, 0]]}))
            receipt = success(station.post('/receipts', {'bundle': issued['bundle']}))['receipt']

        impressions = {}
        handovers = {}
        for number, (request, (sheet, offset)) in enumerate(measurements.items()):
            success(station.post(f'/sheets/{sheet}/trials', paper_trial))
            impressions[request] = success(station.post('/impressions', {
                'request': request, 'sheet': sheet, 'receipt': receipt, 'offset': offset,
            }))
            delivery = f'H{number}'
            handovers[delivery] = success(station.post('/handover', {
                'request': delivery, 'sheet': sheet,
            }))

    with running(serve_station, station_db) as station:
        actual = {key: success(station.get(f'/impressions/{key}')) for key in impressions}
        downstream_actual = {
            key: success(station.post('/handover', {'request': key, 'sheet': value['sheet']}))
            for key, value in handovers.items()
        }

    provenance = {'edition': issued['edition'], 'receipt': receipt, 'revision': revision,
                  'art': '街巷窗花', 'size': [3, 1]}
    expected = {
        'I0': {**provenance, 'request': 'I0', 'sheet': 'S0', 'offset': [0, 0],
               'surface': [[None, '蓝', None]], 'trial': {'sheet': 'S0', 'sequence': 1}},
        'I1': {**provenance, 'request': 'I1', 'sheet': 'S1', 'offset': [1, 0],
               'surface': [['蓝', None, None]], 'trial': {'sheet': 'S1', 'sequence': 1}},
    }
    downstream_expected = {
        'H0': {**expected['I0'], 'request': 'H0', 'impression': 'I0'},
        'H1': {**expected['I1'], 'request': 'H1', 'impression': 'I1'},
    }
    check_equal(impressions, expected, 'MEASURED_PAPER_SURFACE')
    check_equal(actual, expected, 'IMPRESSION_REPLAY')
    check_equal(handovers, downstream_expected, 'HANDOVER_SNAPSHOT')
    check_equal(downstream_actual, downstream_expected, 'HANDOVER_REPLAY')
    return {
        'case_id': 'v5',
        'input': {'drawing': drawing, 'trials': {'S0': paper_trial, 'S1': paper_trial},
                  'measurements': measurements},
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': ['issue/approval.py', 'issue/intake.py', 'paper/trial.py',
                       'press/registration.py', 'press/apply.py', 'press/commit.py',
                       'handover/close.py', 'handover/lookup.py'],
        'oracle': '清除原列 0。S0 平移零格后清第一格，S1 右移一格后清第二格。交件按实际纸号引用相应首执。',
    }


if __name__ == '__main__':
    with TemporaryDirectory(prefix='print-workshop-demo-') as directory:
        result = run_day(Path(directory))
    print('POINTWISE_SCENARIO ' + json.dumps(result, ensure_ascii=False, separators=(',', ':')))
