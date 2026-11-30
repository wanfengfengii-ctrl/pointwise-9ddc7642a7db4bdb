import json
from contextlib import closing

from tests import WorkshopCase, clear, paint
from workshop_protocol import open_database


class ReleaseTests(WorkshopCase):
    def test_revision_stays_frozen(self):
        old_proof, old = self.prepared([[paint('红')]])
        new_proof, new = self.prepared([[paint('蓝')]])
        self.assertNotEqual(old['edition'], new['edition'])
        self.assertEqual(self.proof(old_proof['revision']), old_proof)
        old_receipt = self.receive(old)['receipt']
        new_receipt = self.receive(new)['receipt']
        self.stop_source()
        for sheet, receipt, proof, color in (
            ('旧版纸', old_receipt, old_proof, '红'), ('新版纸', new_receipt, new_proof, '蓝'),
        ):
            with self.subTest(sheet=sheet):
                self.trial(sheet, [])
                result = self.print_sheet(sheet, receipt, sheet)
                self.assertEqual(result['surface'], [[color, None, None]])
                self.assertEqual(result['revision'], proof['revision'])

    def test_unknown_layer_action(self):
        document = self.drawing([[paint('红'), {'x': 1, 'y': 0, 'action': 'wash'}]])
        self.expect(self.source.post('/revisions', document), 400, 'unknown_layer_action')
        self.expect(self.source.get('/proofs/R1'), 404, 'unknown_revision')
        self.expect(self.source.post('/editions', {'revision': 'R1', 'offsets': [[0, 0]]}),
                    404, 'unknown_revision')
        control = self.register([[paint('红')]])
        self.assertEqual(control, 'R1')
        self.assertEqual(self.proof(control)['surface'], [['红', None, None]])
        self.assertEqual(self.release(control)['edition'], 'E1')

    def test_invalid_coordinate(self):
        for action, error in ((clear(3), 'invalid_art_cell'), (clear(-1), 'invalid_art_cell'),
                              (clear(True), 'invalid_art_cell'), (clear(0, 1), 'invalid_art_cell')):
            with self.subTest(action=action):
                self.expect(self.source.post('/revisions', self.drawing([[action]])), 400, error)
        self.expect(self.source.post('/revisions', self.drawing([[clear(), paint('红')]])),
                    400, 'duplicate_layer_cell')
        self.expect(self.source.post('/revisions', self.drawing([], offsets=[[0, False]])),
                    400, 'invalid_offsets')
        self.assertEqual(self.register([]), 'R1')

    def test_proof_snapshot(self):
        revision = self.register([[paint('灰', 0, 1), paint('红', 1, 0)], [clear(1, 0)]],
                                 size=(2, 2))
        request = {'revision': revision, 'offsets': [[0, 0]]}
        self.expect(self.source.post('/editions', request), 409, 'revision_not_proofed')
        expected = {'revision': revision, 'art': '窗花', 'grid': {'width': 2, 'height': 2},
                    'surface': [[None, None], ['灰', None]]}
        self.assertEqual(self.proof(revision), expected)
        self.reopen_source()
        with closing(open_database(self.source_db)) as db:
            stored = db.execute('SELECT snapshot FROM proofs WHERE revision = ?', (revision,)).fetchone()
            self.assertEqual(json.loads(stored['snapshot']), expected)
        self.assertEqual(self.proof(revision), expected)
        self.assertEqual(self.release(revision, [[0, 0]])['edition'], 'E1')

    def test_requested_revision(self):
        first_proof, initial = self.prepared([[paint('红')]])
        self.prepared([[paint('蓝')]])
        revision = first_proof['revision']
        reissued = self.release(revision)
        self.assertNotEqual(reissued['edition'], initial['edition'])
        self.assertEqual(reissued['bundle']['body']['revision'], revision)
        receipt = self.receive(reissued)['receipt']
        self.stop_source()
        self.trial('旧修订重发', [])
        result = self.print_sheet('i', receipt, '旧修订重发', (1, 0))
        self.assertEqual(result['revision'], revision)
        self.assertEqual(result['surface'], [[None, '红', None]])

    def test_release_position_subset(self):
        revision = self.register([[paint('红')]])
        self.proof(revision)
        value = {'revision': revision, 'offsets': [[0, 0], [0, 1]]}
        self.expect(self.source.post('/editions', value), 422, 'unapproved_release_position')
        self.expect(self.source.post('/editions', {**value, 'offsets': [[1, 0], [1, 0]]}),
                    400, 'duplicate_offset')
        issued = self.release(revision, [[1, 0]])
        self.assertEqual(issued['edition'], 'E1')
        self.assertEqual(issued['bundle']['body']['positions'], [
            {'offset': [1, 0], 'cells': [[1, 0, '红']]},
        ])
        receipt = self.receive(issued)['receipt']
        self.stop_source()
        self.trial('纸')
        self.expect(self.post_impression('印', receipt, '纸'), 422, 'unapproved_position')
        self.assertEqual(self.print_sheet('印', receipt, '纸', (1, 0))['surface'],
                         [['蓝', '红', None]])
