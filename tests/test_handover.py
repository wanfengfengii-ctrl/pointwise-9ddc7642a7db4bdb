from tests import WorkshopCase, clear, paint


class HandoverTests(WorkshopCase):
    def test_closed_sheet_replay(self):
        receipt = self.setup_press([[clear()]])
        self.trial('纸一')
        first = self.print_sheet('i1', receipt, '纸一')
        delivery = self.expect(self.post_handover('h1', '纸一'))
        self.assertEqual(delivery['surface'], [[None, '蓝', None]])
        self.assertEqual((delivery['impression'], delivery['edition'], delivery['trial']),
                         ('i1', first['edition'], {'sheet': '纸一', 'sequence': 1}))
        self.reopen_station()
        self.trial('纸二')
        self.print_sheet('i2', receipt, '纸二', (1, 0))
        other = self.expect(self.post_handover('h2', '纸二'))
        self.assertEqual(other['surface'], [['蓝', None, None]])
        self.assertEqual(self.expect(self.lookup('i1')), first)
        self.assertEqual(self.print_sheet('i1', receipt, '纸一'), first)
        self.assertEqual(self.expect(self.post_handover('h1', '纸一')), delivery)

    def test_trial_sheet_is_ineligible(self):
        self.trial('试印纸')
        self.expect(self.post_handover('h', '试印纸'), 409, 'sheet_not_impressed')
        self.expect(self.post_handover('h', '未知纸'), 404, 'unknown_sheet')
        self.assertIsNone(self.delivery_state('h'))

    def test_impression_replay_conflict(self):
        _, issued = self.prepared([[clear()]])
        _, other = self.prepared([[paint('红')]])
        receipt = self.receive(issued)['receipt']
        another_receipt = self.receive(other)['receipt']
        self.stop_source()
        self.trial('原纸')
        self.trial('另一纸')
        self.expect(self.post_impression('i', 'C999', '原纸'), 404, 'unknown_receipt')
        self.expect(self.post_impression('i', receipt, '未知纸'), 404, 'unknown_sheet')
        original = self.print_sheet('i', receipt, '原纸')
        self.reopen_station()
        before = self.paper_state('另一纸')
        for arguments in ((receipt, '原纸', (1, 0)), (receipt, '另一纸', (0, 0)),
                          (another_receipt, '原纸', (0, 0))):
            with self.subTest(arguments=arguments):
                self.expect(self.post_impression('i', *arguments), 409, 'impression_request_conflict')
        self.assertEqual(self.paper_state('另一纸'), before)
        self.assertEqual(self.expect(self.lookup('i')), original)
        self.assertEqual(self.print_sheet('i', receipt, '原纸'), original)

    def test_trial_after_impression(self):
        receipt = self.setup_press([[clear()]])
        self.trial('纸')
        first = self.print_sheet('i', receipt, '纸')
        before = self.paper_state('纸')
        self.expect(self.post_trial('纸', [[0, 0, '黄']]), 409, 'sheet_sealed')
        self.expect(self.post_impression('i-later', receipt, '纸'), 409, 'sheet_sealed')
        self.expect(self.lookup('i-later'), 404, 'unknown_impression')
        self.assertEqual(self.paper_state('纸'), before)
        self.assertEqual(self.expect(self.lookup('i')), first)

    def test_handover_replay_offset(self):
        receipt = self.setup_press([[clear()]])
        first = {}
        for number, offset in enumerate(((0, 0), (1, 0))):
            sheet, request, handover = f'S{number}', f'I{number}', f'H{number}'
            self.trial(sheet)
            impression = self.print_sheet(request, receipt, sheet, offset)
            first[handover] = self.expect(self.post_handover(handover, sheet))
            self.assertEqual(first[handover]['edition'], impression['edition'])
        self.assertEqual(first['H0']['surface'], [[None, '蓝', None]])
        self.assertEqual(first['H1']['surface'], [['蓝', None, None]])
        self.assertEqual(first['H0']['offset'], [0, 0])
        self.assertEqual(first['H1']['offset'], [1, 0])
        self.reopen_station()
        for handover, original in first.items():
            with self.subTest(handover=handover):
                replay = self.expect(self.post_handover(handover, original['sheet']))
                self.assertEqual(replay, original)
                impression = self.expect(self.lookup(replay['impression']))
                self.assertEqual(replay['surface'], impression['surface'])
                self.assertEqual(replay['offset'], impression['offset'])

    def test_handover_replay_conflict(self):
        receipt = self.setup_press([[]])
        for sheet in ('A', 'B'):
            self.trial(sheet)
            self.print_sheet(f'i-{sheet}', receipt, sheet)
        original = self.expect(self.post_handover('h', 'A'))
        self.reopen_station()
        self.expect(self.post_handover('h', 'B'), 409, 'handover_request_conflict')
        self.assertEqual(self.delivery_state('h'), original)
        self.assertEqual(self.expect(self.post_handover('h-B', 'B'))['impression'], 'i-B')

    def test_initialization_preserves_work(self):
        proof, issued = self.prepared([[paint('红')]])
        receipt = self.receive(issued)['receipt']
        self.trial('已印纸')
        impression = self.print_sheet('i', receipt, '已印纸')
        delivery = self.expect(self.post_handover('h', '已印纸'))
        self.trial('未印纸')
        self.trial('未印纸', [[1, 0, '黄']])
        before = self.paper_state('未印纸')
        self.reopen_source()
        self.assertEqual(self.proof(proof['revision']), proof)
        reissued = self.release(proof['revision'])
        self.assertNotEqual(reissued['edition'], issued['edition'])
        self.stop_source()
        self.reopen_station()
        self.reopen_station()
        self.assertEqual(self.receive(issued)['receipt'], receipt)
        self.assertEqual(self.paper_state('未印纸'), before)
        actual = self.print_sheet('i-other', receipt, '未印纸')
        self.assertEqual(actual['surface'], [['红', '黄', None]])
        self.assertEqual(actual['trial'], {'sheet': '未印纸', 'sequence': 2})
        self.assertEqual(self.expect(self.lookup('i')), impression)
        self.assertEqual(self.expect(self.post_handover('h', '已印纸')), delivery)

    def test_same_surface_different_eligibility(self):
        receipt = self.setup_press([[]])
        trial_only = self.trial('A')
        self.trial('B')
        impression = self.print_sheet('i-B', receipt, 'B')
        self.assertEqual(trial_only['surface'], impression['surface'])
        self.assertEqual(self.expect(self.post_handover('h-B', 'B'))['impression'], 'i-B')
        self.expect(self.post_handover('h-A', 'A'), 409, 'sheet_not_impressed')
        self.assertIsNone(self.delivery_state('h-A'))

    def test_after_failed_impression(self):
        receipt = self.setup_press([[clear(1)]])
        self.trial('B')
        self.print_sheet('i-B', receipt, 'B', (1, 0))
        self.trial('A', size=(2, 1))
        self.expect(self.post_impression('i-A', receipt, 'A', (1, 0)), 422, 'outside_paper')
        self.expect(self.lookup('i-A'), 404, 'unknown_impression')
        self.expect(self.post_handover('h-A', 'A'), 409, 'sheet_not_impressed')
        self.assertIsNone(self.delivery_state('h-A'))
        self.assertEqual(self.expect(self.post_handover('h-B', 'B'))['impression'], 'i-B')
        self.print_sheet('i-A', receipt, 'A')
        self.assertEqual(self.expect(self.post_handover('h-A', 'A'))['surface'], [['蓝', None]])
