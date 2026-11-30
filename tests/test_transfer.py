import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote

from demo import Client, check_equal
from issue.source_http import serve_source
from press.station_http import serve_station
from transfer_fixture import ReplyRelay, running_relay, seed


@contextmanager
def station(database, **settings):
    with serve_station(database, **settings) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def ok(response, status=200):
    actual, body = response
    if actual != status:
        raise AssertionError(f'HTTP {actual}: {body}')
    return body


class TransferCase(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory(prefix='print-transfer-test-')))
        self.alpha_db = directory / 'alpha.sqlite3'
        self.beta_db = directory / 'beta.sqlite3'
        self.source_db = directory / 'source.sqlite3'
        self.alpha_stack = self.enterContext(ExitStack())
        self.beta_stack = self.enterContext(ExitStack())
        self.source = self.enterContext(_running_source(self.source_db))
        self.beta = self.beta_stack.enter_context(station(self.beta_db, station='B'))
        self.start_alpha()
        seed(self.source, self.alpha, self.beta)

    def start_alpha(self, peer=None):
        target = peer if peer is not None else f'http://127.0.0.1:{self.beta.port}'
        self.alpha = self.alpha_stack.enter_context(
            station(self.alpha_db, station='A', peer=target))

    def stop_alpha(self):
        self.alpha_stack.close()

    def transfer(self, request='X', impression='IF', band=(0, 0, 3), receiver='B'):
        return self.alpha.post('/transfers', {
            'request': request, 'impression': impression, 'row': band[0],
            'start': band[1], 'end': band[2], 'receiver': receiver,
        })

    def use(self, request, sheet, at, transfer='X'):
        return self.beta.post('/transfer-uses', {
            'request': request, 'transfer': transfer, 'sheet': sheet, 'at': list(at),
        })

    def returned(self, request, transfer='X'):
        return self.beta.post('/transfer-returns', {'request': request, 'transfer': transfer})

    def test_transfer_used_blocks_film_delivery(self):
        accepted = ok(self.transfer(), 202)
        self.assertEqual(accepted, {'transfer': 'X', 'state': 'pending'})
        self.assertEqual(ok(self.beta.get('/transfer-decisions/X'), 202),
                         {'transfer': 'X', 'state': 'pending'})
        used = ok(self.use('U1', 'T', (0, 0)))
        self.assertEqual(used['state'], 'used')
        self.assertEqual(used['surface'], [['红', '黄', '蓝']])
        self.assertEqual(used['cells'], [
            {'from': [0, 0], 'to': [0, 0], 'color': '红'},
            {'from': [2, 0], 'to': [2, 0], 'color': '蓝'},
        ])
        self.assertEqual(used['source'], 'A')
        self.assertEqual(used['receiver'], 'B')
        self.assertEqual(used['film'], 'F')
        self.assertEqual((used['row'], used['start'], used['end']), (0, 0, 3))
        self.assertEqual(ok(self.beta.get('/transfer-decisions/X')), used)
        self.assertEqual(ok(self.alpha.get('/transfers/X')), used)
        self.assertEqual(ok(self.alpha.get('/transfers/X')), used, 'terminal replay')
        status, body = self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'})
        self.assertEqual((status, body), (409, {'error': 'film_consumed'}))
        delivery = ok(self.beta.post('/handover', {'request': 'HT', 'sheet': 'T'}))
        self.assertEqual(delivery['surface'], used['surface'])
        self.assertEqual(delivery['transfer'], used)
        self.assertEqual(delivery['request'], 'HT')
        self.assertEqual(ok(self.beta.post('/handover', {'request': 'HT', 'sheet': 'T'})),
                         delivery, 'handover replay')
        self.assertEqual(ok(self.alpha.get('/impressions/IF'))['surface'],
                         [['红', None, '蓝']], 'film impression still readable')
        self.assertEqual(self.use('U1', 'T', (0, 0)), (200, used))
        status, body = self.use('U1', 'V', (0, 0))
        self.assertEqual((status, body), (409, {'error': 'transfer_request_conflict'}))
        status, body = self.use('U2', 'T', (0, 0))
        self.assertEqual((status, body), (409, {'error': 'transfer_used'}))
        status, body = self.returned('R1')
        self.assertEqual((status, body), (409, {'error': 'transfer_used'}))

    def test_out_of_bounds_then_return(self):
        ok(self.transfer('X2', 'IF2'), 202)
        status, body = self.use('U1', 'U', (1, 0), 'X2')
        self.assertEqual((status, body), (422, {'error': 'outside_paper'}))
        self.assertEqual(ok(self.beta.get('/transfer-decisions/X2'), 202),
                         {'transfer': 'X2', 'state': 'pending'})
        ret = ok(self.beta.post('/transfer-returns', {'request': 'R2', 'transfer': 'X2'}))
        self.assertEqual(ret['state'], 'returned')
        self.assertEqual(ret['request'], 'R2')
        self.assertEqual((ret['row'], ret['start'], ret['end']), (0, 0, 3))
        self.assertEqual(ok(self.alpha.get('/transfers/X2')), ret)
        status, body = self.use('U2', 'U', (0, 0), 'X2')
        self.assertEqual((status, body), (409, {'error': 'transfer_returned'}))
        status, body = self.beta.post('/transfer-returns', {'request': 'R2', 'transfer': 'X2'})
        self.assertEqual(status, 200)
        delivery = ok(self.alpha.post('/handover', {'request': 'HF2', 'sheet': 'F2'}))
        self.assertEqual(delivery['impression'], 'IF2')
        self.assertEqual(delivery['surface'], [['红', None, '蓝']])
        status, body = self.alpha.get('/transfers/X2')
        self.assertEqual(status, 200)

    def test_single_order_and_conflicts(self):
        ok(self.transfer(), 202)
        status, body = self.transfer('X9')
        self.assertEqual((status, body), (409, {'error': 'film_already_transferred'}))
        status, body = self.transfer('X', band=(0, 1, 2))
        self.assertEqual((status, body), (409, {'error': 'transfer_request_conflict'}))
        status, body = self.transfer('Y', 'IF2', (0, 0, 3))
        self.assertEqual(status, 202)
        status, body = self.transfer('Y', 'IF2', (0, 0, 4))
        self.assertEqual((status, body), (409, {'error': 'transfer_request_conflict'}))
        status, body = self.alpha.get('/transfers/missing')
        self.assertEqual((status, body), (404, {'error': 'unknown_transfer'}))
        status, body = self.alpha.post('/transfers', {
            'request': 'Z', 'impression': 'nope', 'row': 0, 'start': 0, 'end': 2,
            'receiver': 'B'})
        self.assertEqual((status, body), (404, {'error': 'unknown_impression'}))

    def test_unknown_and_wrong_receiver(self):
        ok(self.transfer(), 202)
        status, body = self.beta.post('/transfer-uses', {
            'request': 'U1', 'transfer': 'missing', 'sheet': 'T', 'at': [0, 0]})
        self.assertEqual((status, body), (404, {'error': 'unknown_transfer'}))
        status, body = self.beta.get('/transfer-decisions/missing')
        self.assertEqual((status, body), (404, {'error': 'unknown_transfer'}))
        status, body = self.alpha.post('/transfers', {
            'request': 'W', 'impression': 'IF2', 'row': 0, 'start': 0, 'end': 4,
            'receiver': 'B'})
        self.assertEqual((status, body), (422, {'error': 'outside_band'}))
        status, body = self.alpha.post('/transfers', {
            'request': 'V', 'impression': 'IF2', 'row': 0, 'start': 0, 'end': 3,
            'receiver': 'C'})
        self.assertEqual((status, body), (409, {'error': 'wrong_receiver'}))
        self.assertEqual(self.alpha.get('/transfers/V')[0], 404)

    def test_precollected_has_no_offline_use(self):
        body = {'transfer': 'P', 'source': 'A', 'receiver': 'B', 'film': 'FP',
                'impression': 'IP', 'row': 0, 'start': 0, 'end': 1, 'band': ['红']}
        self.assertEqual(ok(self.beta.post('/transfer-authorizations', body), 202),
                         {'transfer': 'P', 'state': 'pending'})
        status, reject = self.use('U9', 'T', (0, 0), 'P')
        self.assertEqual((status, reject), (409, {'error': 'transfer_precollected'}))
        self.assertEqual(ok(self.beta.get('/transfer-decisions/P'), 202),
                         {'transfer': 'P', 'state': 'pending'})
        self.assertEqual(ok(self.beta.post('/transfer-authorizations',
                                           dict(body, hold=False)), 202),
                         {'transfer': 'P', 'state': 'pending'})
        used = ok(self.use('U9', 'T', (0, 0), 'P'))
        self.assertEqual(used['surface'], [['红', '黄', '绿']])
        self.assertEqual(used['cells'],
                         [{'from': [0, 0], 'to': [0, 0], 'color': '红'}])
        self.assertEqual(used['film'], 'FP')

    def test_hold_gates_delivery_until_reconciled(self):
        ok(self.transfer(), 202)
        status, body = self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'})
        self.assertEqual((status, body), (409, {'error': 'film_withheld'}))
        self.assertEqual(ok(self.alpha.get('/transfers/X'), 202),
                         {'transfer': 'X', 'state': 'pending'})
        ret = ok(self.beta.post('/transfer-returns', {'request': 'R1', 'transfer': 'X'}))
        delivery = ok(self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'}))
        self.assertEqual(delivery['impression'], 'IF')
        self.assertEqual(delivery['surface'], [['红', None, '蓝']])
        self.assertEqual(ok(self.alpha.get('/transfers/X')), ret)
        # A later use of the same authorization must fail: the film was signed out.
        status, body = self.use('U1', 'T', (0, 0))
        self.assertEqual((status, body), (409, {'error': 'transfer_returned'}))
        self.assertEqual(self.beta.get('/transfer-decisions/X'), (200, ret))

    def test_reopen_replays_terminal_and_sealed_paper(self):
        ok(self.transfer(), 202)
        used = ok(self.use('U1', 'T', (0, 0)))
        delivery = ok(self.beta.post('/handover', {'request': 'HT', 'sheet': 'T'}))
        self.assertEqual(ok(self.alpha.get('/transfers/X')), used)
        self.stop_alpha()
        self.start_alpha()
        self.assertEqual(ok(self.alpha.get('/transfers/X')), used, 'alpha terminal survives reopen')
        self.assertEqual(ok(self.beta.post('/transfer-uses', {
            'request': 'U1', 'transfer': 'X', 'sheet': 'T', 'at': [0, 0]})), used,
            'beta use replay')
        self.assertEqual(ok(self.beta.get('/transfer-decisions/X')), used)
        self.assertEqual(ok(self.beta.post('/handover', {'request': 'HT', 'sheet': 'T'})),
                         delivery, 'beta sealed handover replay')
        status, body = self.beta.post('/sheets/T/trials', {'size': [3, 1], 'cells': []})
        self.assertEqual((status, body), (409, {'error': 'sheet_sealed'}))
        status, body = self.beta.post('/impressions', {
            'request': 'IX', 'receipt': 'C1', 'sheet': 'T', 'offset': [0, 0]})
        self.assertEqual((status, body), (409, {'error': 'sheet_sealed'}))

    def test_delivered_film_cannot_be_transferred(self):
        self.assertEqual(ok(self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'}))
                         ['impression'], 'IF')
        status, body = self.transfer()
        self.assertEqual((status, body), (409, {'error': 'film_delivered'}))
        self.assertEqual(ok(self.alpha.get('/impressions/IF'))['sheet'], 'F')

    def test_pending_survives_reopen(self):
        self.assertEqual(ok(self.transfer(), 202), {'transfer': 'X', 'state': 'pending'})
        self.stop_alpha()
        self.start_alpha(peer='http://127.0.0.1:1')
        self.assertEqual(ok(self.alpha.get('/transfers/X'), 202),
                         {'transfer': 'X', 'state': 'pending'})
        status, body = self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'})
        self.assertEqual((status, body), (409, {'error': 'film_withheld'}))
        self.stop_alpha()
        self.start_alpha()
        ret = ok(self.beta.post('/transfer-returns', {'request': 'R1', 'transfer': 'X'}))
        self.assertEqual(ok(self.alpha.get('/transfers/X')), ret)

    def test_offline_acceptance_is_pending(self):
        self.stop_alpha()
        self.start_alpha(peer='http://127.0.0.1:1')
        status, body = self.transfer()
        self.assertEqual((status, body), (202, {'transfer': 'X', 'state': 'pending'}))
        status, body = self.alpha.post('/handover', {'request': 'HF', 'sheet': 'F'})
        self.assertEqual((status, body), (409, {'error': 'film_withheld'}))
        self.stop_alpha()
        self.start_alpha()
        status, body = self.transfer()
        self.assertEqual((status, body), (202, {'transfer': 'X', 'state': 'pending'}))


@contextmanager
def _running_source(database):
    with serve_source(database) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    unittest.main()
