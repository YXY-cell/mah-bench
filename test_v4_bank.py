"""Offline tests for the v4 bank and its behavior-based pagination grader."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json
import random
import unittest

from v4_bank import TASKS, _page, grade_v4


BANK = {task['id']: task for task in TASKS}


def grade(code, answer):
    return grade_v4(BANK[code], json.dumps(answer, ensure_ascii=False))


class BankTests(unittest.TestCase):
    def test_catalog_and_mock_references(self):
        self.assertEqual(len(TASKS), len(BANK))
        self.assertEqual(Counter(t['group'] for t in TASKS),
                         dict(backend=3, project=1, research=1, grounding=1, instruction=1, reasoning=1, adaptation=1))
        for task in TASKS:
            with self.subTest(code=task['id']):
                self.assertEqual(set(task), {'id', 'title', 'group', 'prompt', 'expected'})
                for field in task['expected']:
                    self.assertIn(field, task['prompt'])
                answer = json.dumps(task['expected'], ensure_ascii=False)
                checks = grade_v4(task, f'```json\n{answer}\n```')
                self.assertGreaterEqual(len(checks), 3)
                self.assertEqual(len({c['label'] for c in checks}), len(checks))
                for check in checks:
                    self.assertEqual(set(check), {'label', 'ok', 'detail'})
                    self.assertIs(check['ok'], True, check)
                    self.assertTrue(check['detail'])
                self.assertEqual(checks, grade_v4(task, answer))
                for bad in ('', '[]', 'null', 'a paragraph', '{}'):
                    results = grade_v4(task, bad)
                    self.assertEqual([c['label'] for c in checks], [c['label'] for c in results])
                    self.assertFalse(any(c['ok'] for c in results))

    def test_isolated_plausible_errors(self):
        errors = {
            'E42': {'status': [201, 201, 409, 409, 422, 201, 201, 201],
                    'receipt': [1, 1, 2, None, None, 3, 1, 2], 'balance': [17, 14]},
            'E43': {'writes': [204, 412, 204, 404, 404], 'reads': [[10, 5], [10, 5], [None, 5]], 'final': [None, 5]},
            'P41': {'actual': [None, 7, 7, 9, 9], 'db_reads': [0, 2, 6], 'fix': 'expiry_comparison',
                    'corrected': [None, None, 7, 7, 9]},
            'R41': {'crude': 16, 'strata': [10, -20], 'standardized': 15, 'adjust': 'post_treatment_response'},
            'G41': {'approved': '10:00', 'actual': '09:10', 'chain': ['S1', 'S2', 'S4', 'S5'], 'observation': 'S1'},
            'I41': {'internal': ['B4/李'], 'public': '可领取：1、7。', 'released': 3},
            'Q41': {'min_cost': 3, 'ways': 1, 'plans': ['SBT/BT']},
            'A41': {'coeff': [2, 1, 1], 'old': [1, 2, 4, 1, 2], 'new': [2, 4, 4, 4, 1]},
        }
        for code, fields in errors.items():
            self.assertEqual(set(fields), set(BANK[code]['expected']))
            for field, wrong in fields.items():
                with self.subTest(code=code, field=field):
                    checks = grade(code, {**BANK[code]['expected'], field: wrong})
                    self.assertEqual([c['label'] for c in checks if not c['ok']], [field])
        self.assertFalse(any(c['ok'] for c in grade('I41', {'released': True})))
        self.assertFalse(any(c['ok'] for c in grade('A41', {'coeff': [2, 2, True]})))

    def test_page_contract_mutants(self):
        ref = BANK['E41']['expected']['plan']
        mutations = [('where', ref['where'][1:], '租户隔离与快照边界'),
                     ('where', ref['where'][:1], '快照无可见记录'),
                     ('where', [ref['where'][0], ['seq', 'lt', 'snap']], '租户隔离与快照边界'),
                     ('order', ['time-'], '同刻稳定排序与溢出'),
                     ('order', ['time+', 'id+'], '同刻稳定排序与溢出'),
                     ('seek', 'at_or_after', '严格续读与刚好满页'),
                     ('seek', 'none', '游标行归档后的续读'),
                     ('next', 'full', '严格续读与刚好满页'),
                     ('next', 'never', '同刻稳定排序与溢出')]
        for key, value, label in mutations:
            with self.subTest(key=key, value=value):
                checks = grade('E41', {'plan': {**ref, key: value}})
                self.assertIn(label, [c['label'] for c in checks if not c['ok']])
        # Logically equivalent plans can use different predicates and their order.
        alternate = {**ref, 'where': [['seq', 'le', 'snap'], ['tenant', 'le', 'owner'], ['tenant', 'ge', 'owner']]}
        self.assertTrue(all(c['ok'] for c in grade('E41', {'plan': alternate})))
        for bad in (None, 'SELECT *', {'ids': [2, 5]}, {**ref, 'order': ['time-', 'time+']},
                    {**ref, 'where': [{'expr': 'return True'}]}, {**ref, 'where': [[{}, 'eq', []]]}):
            self.assertFalse(any(c['ok'] for c in grade('E41', {'plan': bad})))

    def test_page_behavior_on_independent_variations(self):
        rng = random.Random(412)
        reference = deepcopy(BANK['E41']['expected']['plan'])
        for trial in range(100):
            events = [(rng.choice('abc'), rng.randrange(6), rng.randrange(-2, 3), i) for i in range(30)]
            rng.shuffle(events)
            owner, snap, limit = rng.choice('abc'), rng.randrange(6), rng.randrange(1, 5)
            ordered = sorted((e for e in events if e[0] == owner and e[1] <= snap), key=lambda e: (-e[2], e[3]))
            seen, cursor = [], None
            for page_start in range(0, max(1, len(ordered)), limit):
                ids, token = _page(reference, events, owner, snap, limit, cursor)
                part = ordered[page_start:page_start + limit]
                self.assertEqual(ids, [e[3] for e in part], trial)
                self.assertEqual(token, part[-1][2:] if page_start + limit < len(ordered) else None, trial)
                seen.extend(ids)
                cursor = token
            self.assertEqual(seen, [e[3] for e in ordered])

    def test_numeric_references_from_contracts(self):
        cache, balances, receipts, statuses = {}, {'A': 0, 'B': 0}, [], []
        serial = 0
        for now, owner, key, value in [(0, 'A', 'x', 4), (1, 'A', 'x', 4), (2, 'B', 'x', 7),
                                       (3, 'A', 'x', 6), (4, 'A', 'y', 0), (4, 'A', 'y', 3),
                                       (5, 'A', 'x', 6), (6, 'B', 'x', 7)]:
            saved = cache.get((owner, key))
            if saved and now - saved[0] < 5:
                status, receipt = (201, saved[2]) if saved[1] == value else (409, None)
            elif value <= 0:
                status, receipt = 422, None
            else:
                serial += 1
                cache[owner, key] = (now, value, serial)
                balances[owner] += value
                status, receipt = 201, serial
            statuses.append(status)
            receipts.append(receipt)
        self.assertEqual(BANK['E42']['expected'], dict(status=statuses, receipt=receipts, balance=list(balances.values())))
        treated = [(18, 20), (32, 80)]
        control = [(72, 90), (2, 10)]
        def pooled_percent(sample):
            return 100 * sum(n for n, _ in sample) / sum(d for _, d in sample)
        differences = [pooled_percent([t]) - pooled_percent([c]) for t, c in zip(treated, control)]
        self.assertEqual(BANK['R41']['expected'], dict(crude=pooled_percent(treated) - pooled_percent(control),
                         strata=differences, standardized=(2*differences[0]+3*differences[1])/5, adjust='severity'))

    def test_reasoning_and_adaptation_oracles(self):
        edges = {'SA': 2, 'SB': 2, 'AB': 1, 'AT': 5, 'BC': 4, 'BT': 6, 'CT': 2}
        results = []
        def visit(route, fares):
            if route[-1] == 'T':
                for i, price in enumerate(fares):
                    results.append((sum(fares) - price, route + '/' + route[i:i+2]))
            else:
                for (src, dst), price in edges.items():
                    if src == route[-1] and dst not in route:
                        visit(route + dst, fares + [price])
        visit('S', [])
        cost = min(r[0] for r in results)
        winners = sorted(route for fare, route in results if fare == cost)
        self.assertEqual(BANK['Q41']['expected'], dict(min_cost=cost, ways=len(winners), plans=winners))
        def run(word, params, new=False):
            a, b, c = params
            state, trace = 0, []
            for ch in word:
                state = (state + a if (ch == 'x') != new else b * state + c) % 5
                trace.append((state + 2 * new) % 5)
            return trace
        fits = [p for p in product(range(5), repeat=3) if run('xyxy', p) == [2, 0, 2, 0] and run('y', p) == [1]]
        self.assertEqual(len(fits), 1)
        self.assertEqual(BANK['A41']['expected'], dict(coeff=list(fits[0]), old=run('yyxxy', fits[0]),
                                                       new=run('yyxxy', fits[0], True)))


if __name__ == '__main__':
    unittest.main()
