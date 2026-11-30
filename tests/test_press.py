from contextlib import closing
from copy import deepcopy

from issue.bundle import bundle_fingerprint
from press.station_db import open_station
from tests import BLUE, WorkshopCase, clear, paint


class PressTests(WorkshopCase):
    def test_same_proof_different_transfer(self):
        clear_proof, clear_edition = self.prepared([[clear()]], art='同清样清除版')
        keep_proof, keep_edition = self.prepared([[]], art='同清样保留版')
        self.assertEqual(clear_proof['surface'], [[None, None, None]])
        self.assertEqual(clear_proof['surface'], keep_proof['surface'])
        rc = self.receive(clear_edition)['receipt']
        rk = self.receive(keep_edition)['receipt']
        self.stop_source()
        self.trial('清除纸')
        self.trial('保留纸')
        cleared = self.print_sheet('清除终印', rc, '清除纸')
        retained = self.print_sheet('保留终印', rk, '保留纸')
        self.assertEqual(cleared['surface'], [[None, '蓝', None]], 'CLEAR_AND_KEEP_SURFACES')
        self.assertEqual(retained['surface'], [['蓝', '蓝', None]], 'CLEAR_AND_KEEP_SURFACES')
        delivery = self.expect(self.post_handover('清除交件', '清除纸'))
        self.assertEqual((delivery['surface'], delivery['edition'], delivery['impression']),
                         ([[None, '蓝', None]], clear_edition['edition'], '清除终印'))

    def test_last_effect(self):
        proof, issued = self.prepared([[paint('灰')], [clear()], [paint('红')],
                                       [{'x': 0, 'y': 0, 'action': 'keep'}]])
        self.assertEqual(proof['surface'], [['红', None, None]])
        self.assertEqual(set(issued['bundle']['body']), {'art', 'revision', 'positions'})
        self.assertEqual(issued['bundle']['body']['positions'], [
            {'offset': [0, 0], 'cells': [[0, 0, '红']]},
            {'offset': [1, 0], 'cells': [[1, 0, '红']]},
        ])
        receipt = self.receive(issued)['receipt']
        self.stop_source()
        self.trial('罩红纸')
        self.assertEqual(self.print_sheet('i', receipt, '罩红纸', (1, 0))['surface'],
                         [['蓝', '红', None]])

    def test_current_underprint(self):
        receipt = self.setup_press([[clear()]])
        self.trial('纸')
        self.trial('纸', [[1, 0, '黄'], [2, 0, '紫']])
        result = self.print_sheet('i', receipt, '纸')
        self.assertEqual(result['surface'], [[None, '黄', '紫']])
        self.assertEqual(result['trial'], {'sheet': '纸', 'sequence': 2})

    def conflicting_bundle(self, issued):
        bundle = deepcopy(issued['bundle'])
        bundle['body']['positions'][0]['cells'][0][2] = '蓝'
        del bundle['fingerprint']
        bundle['fingerprint'] = bundle_fingerprint(bundle)
        return bundle

    def test_receipt_conflict_keeps_original(self):
        _, issued = self.prepared([[paint('红')]])
        received = self.receive(issued)
        conflict = self.conflicting_bundle(issued)
        self.expect(self.station.post('/receipts', {'bundle': conflict}), 409, 'edition_conflict')
        self.assertEqual(self.receive(issued), received)
        self.stop_source()
        self.trial('纸')
        result = self.print_sheet('i', received['receipt'], '纸')
        self.assertEqual(result['surface'], [['红', '蓝', None]])

    def test_same_bundle_replay(self):
        _, issued = self.prepared([[clear()]])
        damaged = deepcopy(issued['bundle'])
        damaged['body']['revision'] = 'R999'
        self.expect(self.station.post('/receipts', {'bundle': damaged}), 400, 'bad_bundle_fingerprint')
        received = self.receive(issued)
        self.assertEqual(received['receipt'], 'C1')
        reordered = dict(reversed(list(issued['bundle'].items())))
        self.assertEqual(self.expect(self.station.post('/receipts', {'bundle': reordered})), received)
        self.stop_source()
        self.reopen_station()
        self.assertEqual(self.receive(issued), received)

    def test_reopen_conflict(self):
        _, issued = self.prepared([[paint('红')]])
        received = self.receive(issued)
        conflict = self.conflicting_bundle(issued)
        self.stop_source()
        self.reopen_station()
        self.expect(self.station.post('/receipts', {'bundle': conflict}), 409, 'edition_conflict')
        self.reopen_station()
        self.trial('纸', [])
        result = self.print_sheet('i', received['receipt'], '纸')
        self.assertEqual((result['surface'], result['edition'], result['receipt']),
                         ([['红', None, None]], issued['edition'], received['receipt']))

    def test_measured_offset(self):
        receipt = self.setup_press([[paint('红')]])
        self.trial('零位')
        self.trial('右移')
        zero = self.print_sheet('I0', receipt, '零位')
        right = self.print_sheet('I1', receipt, '右移', (1, 0))
        self.assertEqual((zero['offset'], zero['surface']), ([0, 0], [['红', '蓝', None]]))
        self.assertEqual((right['offset'], right['surface']), ([1, 0], [['蓝', '红', None]]),
                         'MEASURED_OFFSET_SURFACE')
        self.assertEqual(self.expect(self.lookup('I1')), right)

    def test_same_color_trial_provenance(self):
        receipt = self.setup_press([[]])
        self.trial('一次纸')
        self.trial('两次纸')
        self.trial('两次纸')
        _, history = self.paper_state('两次纸')
        self.assertEqual([trial['sequence'] for trial in history], [1, 2])
        self.assertEqual([trial['cells'] for trial in history], [BLUE, BLUE])
        self.assertEqual([trial['surface'] for trial in history], [[['蓝', '蓝', None]]] * 2)
        one = self.print_sheet('i-1', receipt, '一次纸')
        two = self.print_sheet('i-2', receipt, '两次纸')
        self.assertEqual(one['surface'], two['surface'])
        self.assertEqual(one['trial'], {'sheet': '一次纸', 'sequence': 1})
        self.assertEqual(two['trial'], {'sheet': '两次纸', 'sequence': 2})

    def test_invalid_trial_keeps_surface(self):
        self.expect(self.post_trial('未登记', [[3, 0, '红']]), 422, 'outside_paper')
        self.assertEqual(self.paper_state('未登记'), (None, []))
        self.trial('试印纸')
        before = self.paper_state('试印纸')
        self.expect(self.post_trial('试印纸', [[0, 0, '红'], [3, 0, '红']]), 422, 'outside_paper')
        self.expect(self.post_trial('试印纸', [], (2, 1)), 409, 'sheet_size_conflict')
        self.assertEqual(self.paper_state('试印纸'), before)
        result = self.trial('试印纸', [[0, 0, None]])
        self.assertEqual(result['trial']['sequence'], 2)
        self.assertEqual(result['surface'], [[None, '蓝', None]])

    def test_unapproved_position(self):
        receipt = self.setup_press([[clear()]])
        self.trial('纸')
        before = self.paper_state('纸')
        self.expect(self.post_impression('i', receipt, '纸', (-1, 0)), 422, 'unapproved_position')
        self.expect(self.post_impression('i', receipt, '纸', (True, 0)), 400, 'invalid_measured_offset')
        self.expect(self.lookup('i'), 404, 'unknown_impression')
        self.assertEqual(self.paper_state('纸'), before)
        self.assertEqual(self.print_sheet('i', receipt, '纸', (1, 0))['surface'], [['蓝', None, None]])

    def test_action_crosses_paper_edge(self):
        receipt = self.setup_press([[clear(1)]])
        self.trial('窄纸', size=(2, 1))
        before = self.paper_state('窄纸')
        self.expect(self.post_impression('i', receipt, '窄纸', (1, 0)), 422, 'outside_paper')
        self.expect(self.lookup('i'), 404, 'unknown_impression')
        self.assertEqual(self.paper_state('窄纸'), before)
        self.assertEqual(self.print_sheet('i', receipt, '窄纸')['surface'], [['蓝', None]])

    def test_mixed_targets(self):
        receipt = self.setup_press([[clear(), paint('红', 2)]])
        self.trial('纸', BLUE + [[2, 0, '黄']])
        before = self.paper_state('纸')
        self.expect(self.post_impression('i', receipt, '纸', (1, 0)), 422, 'outside_paper')
        self.expect(self.lookup('i'), 404, 'unknown_impression')
        self.assertEqual(self.paper_state('纸'), before)
        self.assertEqual(self.print_sheet('i', receipt, '纸')['surface'], [[None, '蓝', '红']])

    def test_receipt_write_rollback(self):
        receipt = self.setup_press([[clear()]])
        self.trial('纸')
        before = self.paper_state('纸')
        with closing(open_station(self.station_db)) as db:
            db.execute('''
                CREATE TRIGGER stop_one_impression BEFORE INSERT ON impressions
                WHEN NEW.request = 'i-rollback'
                BEGIN SELECT RAISE(ABORT, 'stop this receipt'); END
            ''')
        self.expect(self.post_impression('i-rollback', receipt, '纸'), 500, 'storage_failure')
        with closing(open_station(self.station_db)) as db:
            db.execute('DROP TRIGGER stop_one_impression')
        self.reopen_station()
        self.assertEqual(self.paper_state('纸'), before)
        self.expect(self.lookup('i-rollback'), 404, 'unknown_impression')
        self.expect(self.post_handover('h', '纸'), 409, 'sheet_not_impressed')
        result = self.print_sheet('i-rollback', receipt, '纸')
        self.assertEqual(result['surface'], [[None, '蓝', None]])
        self.assertEqual(self.expect(self.post_handover('h', '纸'))['impression'], 'i-rollback')
