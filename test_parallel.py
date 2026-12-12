"""Offline concurrency tests. Synchronization points avoid timing benchmarks."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Lock, get_ident
import unittest
from unittest.mock import patch

import studio_run as runner
import studio_server as server
from test_challenge import QUERIES, actions
from test_studio_keys import Page, post


KEY = 'local-test-key'


def success(answer='OK'):
    return dict(ok=True, http=200, answer=answer)


class ParallelTests(unittest.TestCase):
    def test_submit_limits_and_queue_handoff(self):
        self.assertEqual(runner.new_report('demo')['concurrency'], 1)
        status, body = server.Page.do_GET(Page('/api/status'))
        self.assertEqual((status, json.loads(body)['max_concurrency']), (200, 8))
        with patch.object(server, 'CURRENT', {}), patch.object(server, 'QUEUE', []), \
                patch.object(server, 'start_report_locked', return_value={'id': 'test'}) as start:
            for value in (0, -1, 9, True, False, 2.5, '3', {}, None):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        runner.new_report('demo', concurrency=value)
                    for path in ('/api/runs', '/api/queue'):
                        self.assertEqual(post(path, dict(model='demo', api_key=KEY, concurrency=value))[0], 400)
            start.assert_not_called()
            self.assertFalse(server.QUEUE)
            status, body = post('/api/runs', dict(model='one', api_key=KEY, concurrency=8))
            self.assertEqual((status, json.loads(body)['concurrency']), (202, 8))
            status, body = post('/api/queue', dict(models=['two', 'three'], suite='cs408',
                                                   api_key=KEY, concurrency=3))
            self.assertEqual((status, json.loads(body)['queue'][0]['concurrency']), (202, 3))
            self.assertNotIn(KEY, body)
            with patch.object(server, 'run'):
                server.run_one({}, Event(), KEY)
            self.assertEqual([(c.args[0], c.args[-1]) for c in start.call_args_list],
                             [('one', 8), ('two', 3), ('three', 3)])

    def test_exam_overlaps_in_order_and_preserves_missing(self):
        bank = {q['id']: q for q in runner.questions('math1')}
        first, second, third = list(bank)[:3]
        report = runner.new_report('demo', 'math1', concurrency=3)
        lock = Lock()
        gate = Barrier(3, timeout=5)
        active = peak = 0

        def transport(job, target):
            nonlocal active, peak
            code = job['id']
            if code == 'probe':
                return success()
            with lock:
                active += 1
                peak = max(active, peak)
            try:
                if code in (first, second, third):
                    gate.wait()
                if code == first:
                    raise OSError('private message ' + KEY)
                return success(json.dumps({'answer': bank[code]['answer']}))
            finally:
                with lock:
                    active -= 1

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            runner.run(report, Event(), KEY, folder, transport)
            name = report['id'] + '.json'
            stored = json.loads((folder / name).read_text('utf8'))
            index = json.loads((folder / 'index' / name).read_text('utf8'))
            self.assertEqual(stored, report)
            self.assertEqual(index['summary'], report['summary'])
            self.assertEqual(index['concurrency'], 3)
            self.assertNotIn(KEY, json.dumps(stored))
            self.assertFalse(list(folder.rglob('*.tmp')))
        self.assertEqual((peak, report['status']), (3, '完成'))
        self.assertEqual([row['id'] for row in report['results']], list(bank))
        self.assertEqual(report['summary']['bounds'], [98, 100])
        self.assertIsNone(report['summary']['total'])
        self.assertIsNone(report['results'][0]['points'])
        self.assertEqual(len(report['requests']), len(bank) + 1)

    def test_complete_challenge_and_isolated_grading_failure(self):
        bank = {task['id']: task for task in runner.TASKS}
        tools = {task['id']: actions(task) for task in runner.TOOLS}

        def transport(job, target):
            code = job['id']
            if code in QUERIES:
                answer = {'sql': QUERIES[code]}
            elif code in bank:
                answer = bank[code]['expected']
            elif code.partition('-')[0] in tools:
                task_id, turn = code.split('-')
                answer = tools[task_id][int(turn)-1]
            else:
                return success(job.get('challenge', 'OK'))
            return success(json.dumps(answer))

        report = runner.new_report('demo', concurrency=8)
        with patch.object(runner, 'save'):
            runner.run(report, Event(), KEY, transport=transport)
        self.assertEqual(report['status'], '完成')
        self.assertEqual([row['id'] for row in report['results']], list(bank) + list(tools))
        self.assertEqual(runner.summary(report)['total'], 100)
        report['results'][0]['points'] = 0.99999
        self.assertEqual(runner.summary(report)['total'], 99.99)

        report = runner.new_report('demo', concurrency=2)
        with patch.object(runner, 'TASKS', [bank['P21'], bank['P22']]), \
                patch.object(runner, 'TOOLS', []), patch.object(runner, 'save'), \
                patch.object(runner, 'grade', side_effect=[ValueError(KEY), [dict(ok=True)]]):
            runner.run(report, Event(), KEY, transport=transport)
        self.assertCountEqual([row['points'] for row in report['results']], [None, 1])
        self.assertEqual(runner.summary(report)['diagnostics']['missing'], 1)
        self.assertNotIn(KEY, json.dumps(report))

    def test_tool_conversations_are_isolated_and_controls_serial(self):
        tools = runner.TOOLS[:2]
        conversations = {task['id']: actions(task) for task in tools}
        report = runner.new_report('demo', concurrency=2)
        main = get_ident()
        control_threads = []
        gate = Barrier(2, timeout=5)

        def transport(job, target):
            code, _, turn = job['id'].partition('-')
            if code not in conversations:
                control_threads.append(get_ident())
                return success(job.get('challenge', 'OK'))
            if turn == '1':
                gate.wait()
            return success(json.dumps(conversations[code][int(turn)-1]))

        with patch.object(runner, 'TASKS', []), patch.object(runner, 'TOOLS', tools), \
                patch.object(runner, 'save'):
            runner.run(report, Event(), KEY, transport=transport)
        self.assertEqual(report['status'], '完成')
        self.assertEqual([row['id'] for row in report['results']], list(conversations))
        self.assertTrue(all(row['points'] == 1 for row in report['results']))
        self.assertEqual(set(control_threads), {main})
        phases = [row['phase'] for row in report['requests']]
        self.assertEqual(phases[0], '连接')
        self.assertEqual(phases.count('测速'), 3)
        self.assertGreater(phases.count('缓存'), 0)
        self.assertEqual(phases, sorted(phases, key=['连接','多轮工具','测速','缓存'].index))
        for code, trace in conversations.items():
            rows = [row for row in report['requests'] if row['id'].startswith(code + '-')]
            self.assertEqual([row['id'] for row in rows], [f'{code}-{i+1}' for i in range(len(trace))])
            for turn, row in enumerate(rows, 1):
                self.assertEqual(len(row['messages']), 2 * turn)
                self.assertEqual([json.loads(m['content']) for m in row['messages'] if m['role']=='assistant'],
                                 trace[:turn-1])

    def test_stop_and_rate_limit_drain_in_flight_only(self):
        for manual in (True, False):
            with self.subTest(manual=manual):
                stop = Event()
                limited = Event()
                report = runner.new_report('demo', 'cs408', concurrency=3)
                bank = {q['id']: q for q in runner.questions('cs408')}
                first = next(iter(bank))
                gate = Barrier(3, action=stop.set if manual else None, timeout=5)

                def saved(r, folder):
                    if any(row.get('http') == 429 for row in r['requests']):
                        limited.set()

                def transport(job, target):
                    code = job['id']
                    if code == 'probe':
                        return success()
                    if code in list(bank)[:3]:
                        gate.wait()
                    if not manual:
                        if code == first:
                            return dict(ok=False, http=429, error='http_error')
                        limited.wait(5)
                    return success(json.dumps({'answer': bank[code]['answer']}))

                with patch.object(runner, 'save', side_effect=saved):
                    runner.run(report, stop, KEY, transport=transport)
                self.assertEqual(report['status'], '已停止' if manual else '未完成')
                if not manual:
                    self.assertIn('429', report['stage'])
                self.assertEqual(len(report['requests']), 4)
                self.assertEqual(len(report['results']), 3 if manual else 2)
                self.assertIsNone(runner.summary(report)['total'])

    def test_repeated_failures_halt_without_exposing_exceptions(self):
        def transport(job, target):
            if job['id'] == 'probe':
                return success()
            raise ConnectionError(KEY)

        report = runner.new_report('demo', 'math1', concurrency=4)
        with patch.object(runner, 'save'):
            runner.run(report, Event(), KEY, transport=transport)
        self.assertEqual(report['status'], '未完成')
        self.assertIn('连续三次', report['stage'])
        self.assertLessEqual(len(report['requests']), 1 + 3 + 3)
        self.assertNotIn(KEY, json.dumps(report))

    def test_shutdown_stops_workers_and_discards_waiting_runs(self):
        stop = Event()
        with TemporaryDirectory() as folder, patch.object(server, 'STORE', Path(folder)), \
                patch.object(server, 'CURRENT', {'stop': stop}), patch.object(server, 'QUEUE', [object()]), \
                patch.object(server, 'LocalServer') as local, patch('sys.argv', ['studio_server.py']):
            local.return_value.serve_forever.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                server.main()
            self.assertTrue(stop.is_set())
            self.assertFalse(server.QUEUE)
            local.return_value.server_close.assert_called_once()
