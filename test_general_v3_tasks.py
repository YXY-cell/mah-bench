"""Run offline with python -m unittest test_general_v3_tasks."""
import json
import re
import unittest
from collections import Counter
from itertools import permutations, product

from general_v3_tasks import TASKS
from studio_challenge import grade


class GeneralV3Tests(unittest.TestCase):
    tasks = {t['id']: t for t in TASKS}

    def check_answer(self, code, reference, **mistakes):
        """For each plausible mistake, verify exactly its field loses credit."""
        task = self.tasks[code]
        self.assertEqual(set(task['expected']), set(reference))
        def scored(answer):
            return {row['label']: row['ok'] for row in grade(task, json.dumps(answer, ensure_ascii=False))}
        perfect = dict.fromkeys(reference, True)
        self.assertEqual(scored(reference), perfect)
        for field, wrong in mistakes.items():
            with self.subTest(task=code, field=field):
                self.assertEqual(scored({**reference, field: wrong}), {**perfect, field: False})

    def test_catalog(self):
        self.assertEqual(len(self.tasks), 12)
        self.assertEqual(Counter(t['group'] for t in TASKS),
                         dict(grounding=3, instruction=3, reasoning=3, adaptation=3))
        for t in TASKS:
            self.assertEqual(set(t), {'id', 'group', 'title', 'prompt', 'expected'})
            for field in t['expected']:
                self.assertIn(field, t['prompt'])

    def test_census(self):
        rows = re.findall(r'^(L\d{3})｜([^｜]+)｜([^｜]+)｜([^｜]+)｜(\d+)$',
                          self.tasks['G31']['prompt'], re.M)
        self.assertEqual(len(rows), 105)
        chosen = [max((code, int(n)) for code, place, bird, stamp, n in rows
                      if place == site and code <= 'L092' and bird == '白鹭' and stamp == '复核')
                  for site in ['南堤', '西桥', '北滩']]
        sources, counts = map(list, zip(*chosen))
        self.check_answer('G31', dict(sources=sources, counts=counts, total=sum(counts)),
                          sources=sorted(sources), total=max(counts))

    def test_accession(self):
        self.check_answer('G32', dict(accession='2018-05-09', donor=None, finished=None,
                                      date_evidence=['K1', 'K2']), donor='许明', finished=2022,
                          date_evidence=['K2'])
        # An explicit unknown earns credit, an omitted field does not.
        rows = grade(self.tasks['G32'], '{"finished":null}')
        self.assertEqual([r['label'] for r in rows if r['ok']], ['finished'])

    def test_theatre(self):
        self.check_answer('G33', dict(hall='小厅', time='19:30', sources=['N3', 'N2']),
                          hall='主厅', time='20:15', sources=['N2', 'N3'])

    def test_menu(self):
        self.check_answer('I31', dict(kitchen=['P', 'S'], family=['奶香燕麦', '苹果泥']),
                          kitchen=['S'], family=['燕麦牛奶', '苹果'])

    def test_ferry(self):
        self.check_answer('I32', dict(public='6月15日 23:35停止登船', ops=['06-15 21:35', '06-15 21:45']),
                          public='6月15日 23:45停止登船', ops=['06-16 21:35', '06-16 21:45'])

    def test_lost_and_found(self):
        self.check_answer('I33', dict(desk=['K9', 'U2'], public=['物品一件', '黑伞'], returned=1),
                          public=['红钥匙', '黑伞'], desk=['B7', 'K9', 'U2'])

    def test_cargo(self):
        wins = ['ABD', 'ACD', 'BDEG', 'BEF', 'CDEG', 'CEF']
        self.check_answer('Q31', dict(value=27, ways=6, choices=wins), ways=3, choices=wins[:1], value=28)

    def test_framing(self):
        self.check_answer('Q32', dict(orders=['ABCD', 'ABDC', 'DCAB'], false_claims=[4, 4, 3]),
                          orders=['ABCD', 'ABDC'], false_claims=[3, 4, 4])

    def test_probe(self):
        # Of 100 equally likely units, 44 wet and 9 dry display wet. Forcing
        # closure changes 12 of the 44. Of the 41 remaining, 32 are rainy.
        self.check_answer('Q33', dict(wet='44/53', dry_display='12/53', wet_after='32/41'),
                          wet='11/20', dry_display='3/5', wet_after='32/53')

    def test_press(self):
        examples = [(0, 0, 4), (1, 0, 6), (0, 1, 0), (2, 2, 0)]
        fits = [(a, b, c) for a, b, c in product(range(7), repeat=3)
                if all((a*x+b*y+c) % 7 == z for x, y, z in examples)]
        self.assertEqual(fits, [(2, 3, 4)])
        a, b, c = fits[0]
        tapes = [(3, 5), (5, 1), (0, 4)]
        old = [(a*x+b*y+c) % 7 for x, y in tapes]
        new = [(a*y+b*x+c+1) % 7 for x, y in tapes]
        self.check_answer('A31', dict(coeff=list(fits[0]), old=old, new=new), new=old)

    def test_weaving(self):
        def old(card):
            return ''.join(card['ABCD'.index(c)] for c in 'CADB')
        def new(card):
            woven = old(card)
            return woven[-1] + woven[:-1]
        self.assertEqual(old('MNNP'), 'NMPN')
        cards = ['WXYZ', 'PQPP']
        inverse, = [''.join(p) for p in permutations('1234') if new(p) == '1234']
        self.check_answer('A32', dict(old=list(map(old, cards)), new=list(map(new, cards)), input=inverse),
                          input='1234', new=list(map(old, cards)))

    def test_signpost(self):
        colors = '白青金'
        def trace(word, update):
            state = 0
            out = []
            for i, ch in enumerate(word):
                if ch == 'n':
                    state = 2 - state
                else:
                    steps = 2 if update and i > 0 and word[i-1] == 'n' else 1
                    state = (state + steps) % 3
                out.append(colors[state])
            return out
        words = ['nmmn', 'mnnm', 'nnmm']
        old = [trace(w, False)[-1] for w in words]
        new = [trace(w, True)[-1] for w in words]
        self.check_answer('A33', dict(old=old, new=new, trace=trace(words[0], True)),
                          new=old, trace=trace(words[0], False))


if __name__ == '__main__':
    unittest.main()
