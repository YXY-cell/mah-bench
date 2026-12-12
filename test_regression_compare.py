"""Offline tests using saved-form fields only."""
from copy import deepcopy
import unittest

from regression_compare import compare_runs


def report(ident, day, points):
    ids = ['F41', 'F42', 'P1']
    groups = ['frontend', 'frontend', 'project']
    return dict(id=ident, started=f'2026-07-{day}T10:20:30+00:00', status='完成', model='fixture',
                protocol='messages', version='MAH-4.0', measurement=dict(form_sha256='a'*64, task_ids=ids),
                planned=3, weights={'frontend': dict(planned=2, weight=60, title='前端'),
                                    'project': dict(planned=1, weight=40, title='项目')},
                results=[dict(id=i, title=i, group=g, points=p) for i, g, p in zip(ids, groups, points)])


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.a = report('before', '01', [1, .5, 0])
        self.b = report('after', '02', [.5, .5, 1])

    def compare(self):
        return compare_runs(self.a, self.b)

    def test_weighted_totals_deterministic_order_and_no_mutation(self):
        self.b['suite'] = 'challenge'
        self.b['results'].reverse()
        orig = deepcopy((self.a, self.b))
        result = self.compare()
        self.assertEqual((result['baseline_total'], result['current_total'], result['total_delta']), (45, 70, 25))
        self.assertEqual([r['delta'] for r in result['tasks']], [-50, 0, 100])
        self.assertEqual([r['delta'] for r in result['dimensions']], [-25, 100])
        self.assertEqual(result, self.compare())
        self.assertEqual(orig, (self.a, self.b))

    def test_missing_and_unattempted_do_not_become_declines(self):
        self.a['results'][0]['points'] = None
        self.b['results'].pop(1)
        result = self.compare()
        self.assertIsNone(result['total_delta'])
        self.assertIsNone(result['baseline_total'])
        self.assertEqual([r['delta'] for r in result['tasks']], [None, None, 100])
        self.assertEqual(result['tasks'][0]['baseline_outcome'], 'missing')
        self.assertEqual(result['tasks'][1]['current_outcome'], 'unattempted')
        dim = result['dimensions'][0]
        self.assertEqual((dim['baseline_graded'], dim['current_graded'], dim['paired'], dim['delta']), (1, 1, 0, None))

    def test_missing_both_still_counted_in_plan(self):
        for run in (self.a, self.b):
            run['results'].pop()
        result = self.compare()
        self.assertEqual((result['planned'], result['baseline_graded'], result['current_graded']), (3, 2, 2))
        self.assertIsNone(result['tasks'][-1]['group'])
        self.assertEqual(result['dimensions'][1]['planned'], 1)
        self.assertIsNone(result['total_delta'])

    def test_outcome_change_at_same_score(self):
        self.b['results'][2].update(outcome='truncated', points=0)
        task = self.compare()['tasks'][2]
        self.assertEqual((task['baseline_outcome'], task['current_outcome'], task['delta']), ('wrong', 'truncated', 0))

    def test_concurrency_and_score_resolution(self):
        self.b['concurrency'] = 1
        self.assertEqual(self.compare()['conditions']['concurrency'], 1)
        self.b['concurrency'] = 3
        with self.assertRaisesRegex(ValueError, '并发'):
            self.compare()
        self.a['concurrency'] = 3
        for run in (self.a, self.b):
            run['measurement']['task_levels'] = dict.fromkeys(run['measurement']['task_ids'], '高难')
            for row in run['results']:
                row['points'] = 1
        self.b['results'][0]['points'] = .999
        self.assertEqual(self.compare()['total_delta'], -.03)
        self.b['results'][0]['points'] = .99999
        self.assertEqual(self.compare()['current_total'], 99.99)

    def test_eligibility_and_earlier_in_absolute_time(self):
        for key, value in [('status', '运行中'), ('status', '未完成'), ('suite', 'cs408'), ('id', 'before'),
                           ('version', 'MAH-3.0'), ('model', 'other'), ('base_url', 'https://other.example/v1'),
                           ('protocol', 'chat'), ('protocol', None),
                           ('started', self.a['started']), ('started', '2026-07-01T15:20:30+08:00'),
                           ('started', '2026-07-01T10:20:30'), ('measurement', {}),
                           ('measurement', dict(self.b['measurement'], form_sha256='b'*64))]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                compare_runs(self.a, dict(self.b, **{key: value}))
        self.b['started'] = '2026-07-01T08:20:31-02:00'
        self.assertEqual(self.compare()['total_delta'], 25)

    def test_reject_corrupt_task_or_weight_metadata(self):
        for alter in (lambda b: b['results'].append(b['results'][0]),
                      lambda b: b['results'][0].update(id='unknown'),
                      lambda b: b['results'][0].update(group='project'),
                      lambda b: b['results'][0].update(points=float('nan')),
                      lambda b: b['measurement']['task_ids'].reverse(),
                      lambda b: b['weights']['frontend'].update(planned=1)):
            current = deepcopy(self.b)
            alter(current)
            with self.assertRaises(ValueError):
                compare_runs(self.a, current)


if __name__ == '__main__':
    unittest.main()
