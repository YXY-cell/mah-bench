"""Recompute the fixed answer keys from the published mathematical contracts."""
import itertools
import unittest
from collections import Counter
from fractions import Fraction as F


def bracelets():
    size = 24
    full = (1 << size)-1
    def rotate(mask, k):
        return ((mask << k) | (mask >> (size-k))) & full
    seen, periods = set(), Counter()
    mirror = 0
    # Seed each orbit by a word with the first occupied site at position zero.
    for rest in itertools.combinations(range(2, size-1), 7):
        mask = 1 + sum(1 << i for i in rest)
        if mask in seen or mask & rotate(mask, 1):
            continue
        if mask & rotate(mask, 2) & rotate(mask, 4):
            continue
        rotations = {rotate(mask, i) for i in range(size)}
        reflected = sum(((mask >> i) & 1) << (size-1-i) for i in range(size))
        mirror += reflected in rotations
        seen.update(rotations | {rotate(reflected, i) for i in range(size)})
        periods[len(rotations)] += 1
    return dict(total=sum(periods.values()), symmetric=mirror, periods=sorted(map(list, periods.items())))


def solve_linear(matrix, target):
    rows = [list(map(F, row)) + [F(y)] for row, y in zip(matrix, target)]
    for i in range(len(rows)):
        pivot = next(k for k in range(i, len(rows)) if rows[k][i])
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [v/rows[i][i] for v in rows[i]]
        for k in range(len(rows)):
            if k != i:
                factor = rows[k][i]
                rows[k] = [x-factor*y for x, y in zip(rows[k], rows[i])]
    return [r[-1] for r in rows]


def race():
    wins, loses = 'HHTH', 'THHT'
    # Carry the last symbol even when no nonempty target prefix matches.
    states = ['', 'H', 'HH', 'HHT', 'T', 'TH', 'THH']
    matrix = [[F(i == j) for j in range(len(states))] for i in range(len(states))]
    win = [F(0)]*len(states)
    for i, prefix in enumerate(states):
        heads = F(1, 2) if not prefix else F(2, 3) if prefix[-1] == 'H' else F(1, 4)
        for bit, prob in [('H', heads), ('T', 1-heads)]:
            word = prefix+bit
            if word.endswith(wins):
                win[i] += prob
            elif not word.endswith(loses):
                suffix = max((s for s in states if word.endswith(s)), key=len)
                matrix[i][states.index(suffix)] -= prob
    p = solve_linear(matrix, win)
    duration = solve_linear(matrix, [1]*len(states))
    win_time = solve_linear(matrix, p)
    return dict(p=str(p[0]), mean=str(duration[0]), conditional=str(win_time[0]/p[0]))


def tilings():
    # Column boundary states are (tiles protruding from the previous column, statistic mod 3).
    period, mod = [0, 1, 0, 8, 0], 1000000007
    def column(vector, phase):
        result = Counter()
        def fill(taken, protrude, residue, ways):
            if taken == 15:
                result[protrude, residue] = (result[protrude, residue]+ways) % mod
                return
            free = (15 ^ taken) & -(15 ^ taken)
            fill(taken | free, protrude | free, residue, ways)
            if free < 8 and not taken & (free << 1):
                fill(taken | free | (free << 1), protrude, (residue+(phase==2))%3, ways)
        for (mask, residue), ways in vector.items():
            if not mask & period[phase]:
                fill(mask | period[phase], 0, residue, ways)
        return result

    def multiply(row, mat):
        out = Counter()
        for s, a in row.items():
            for t, b in mat[s].items():
                out[t] = (out[t]+a*b) % mod
        return out

    transition = {}
    for state in itertools.product(range(16), range(3)):
        v = {state: 1}
        for phase in range(5):
            v = column(v, phase)
        transition[state] = v
    def count(n):
        mat, vector = transition, {(0, 0): 1}
        cycles, remainder = divmod(n, 5)
        while cycles:
            if cycles & 1:
                vector = multiply(vector, mat)
            mat = {s: multiply(row, mat) for s, row in mat.items()}
            cycles //= 2
        for phase in range(remainder):
            vector = column(vector, phase)
        return [vector.get((0, i), 0) for i in range(3)]
    return dict(short=count(15), long=count(10**12+15), shifted=count(10**12+20))


def randomization():
    data = [(5,2,-1),(1,3,2),(0,-2,4),(2,0,1),(-3,1,0),(4,5,-1),
            (3,-1,4),(0,2,-3),(1,0,5),(-2,4,1),(5,-3,2),(2,1,-2)]
    def stats(selected):
        return [abs(sum((1 if i in selected else -1)*row[j] for i,row in enumerate(data))) for j in range(3)]
    obs = stats({0,1,4,7,9,11})
    draws = [stats(set(a+b+c)) for a in itertools.combinations(range(4),2)
             for b in itertools.combinations(range(4,8),2) for c in itertools.combinations(range(8,12),2)]
    closed, marginal = [], []
    for j in range(3):
        counts = []
        for size in range(1,4):
            for subset in itertools.combinations(range(3), size):
                if j in subset:
                    counts.append(sum(max(row[k] for k in subset) >= max(obs[k] for k in subset) for row in draws))
        closed.append(max(counts))
        marginal.append(sum(row[j] >= obs[j] for row in draws))
    return dict(observed=obs, denominator=len(draws), marginal=marginal, closed=closed)


def transport():
    tables = []
    # Construct all possible joint tables of the compliers by their row and column margins.
    for a,b,d,e in itertools.product(range(7), repeat=4):
        c, f, g, h = 5-a-b, 6-d-e, 4-a-d, 5-b-e
        i = 5-g-h
        cells = [a,b,c,d,e,f,g,h,i]
        if min(cells) < 0 or c+g != 3:
            continue
        tables.append((d+g+h, b+2*c+f, cells))
    harms = [row[0] for row in tables]
    extreme = sorted((gain, cells) for harm,gain,cells in tables if harm==max(harms))
    return dict(tables=len(tables), harm=[min(harms),max(harms)], gain=extreme[0][0], witness=extreme[0][1])


def recovery():
    observed = [2, 3, 3, 1, 6, 4, 3, 1, 2, 6]
    def run(coeffs, inputs, switch=False):
        a,b,c,d = coeffs
        x,y, out = 1, 4, []
        for u in inputs:
            if switch and u % 2:
                x,y = y,(b*x+a*y+d*u+c) % 7
            else:
                x,y = y,(a*x+b*y+c*u+d) % 7
            out.append(y)
        return out
    training = [3,0,2,6,1,4,2,5,0,3]
    fits = []
    for coeffs in itertools.product(range(7), repeat=4):
        trace = run(coeffs, training)
        errors = [i for i,v in enumerate(trace) if v != observed[i]]
        if len(errors)==1:
            fits.append((coeffs, errors[0], trace[errors[0]]))
    assert len(fits)==1, fits
    coeffs, i, value = fits[0]
    return dict(coeff=list(coeffs), repair=[i+1,value], transfer=run(coeffs,[1,4,2,3,6,5,0,1],True))


def planning():
    values = [(6,1,4,8,0,3),(7,4,2,0,9,1),(0,8,6,3,1,7),
              (9,1,3,4,6,0),(1,7,4,2,0,9),(4,5,0,8,3,2)]
    weights = [1,2,1,3,2,1]
    best = [sum(sorted(row)[-3:]) for row in values]
    candidates = []
    for first in itertools.combinations(range(6),2):
        for follow in itertools.product(sorted(set(range(6))-set(first)), repeat=3):
            regrets = [best[s]-sum(row[i] for i in (*first, follow[s//2])) for s,row in enumerate(values)]
            key = max(regrets), sum(w*r for w,r in zip(weights,regrets))
            code = ''.join('ABCDEF'[i] for i in first+follow)
            candidates.append((key,code,regrets))
    key = min(row[0] for row in candidates)
    bests = sorted((code,regrets) for k,code,regrets in candidates if k==key)
    return dict(objective=list(key), ways=len(bests), policy=bests[0][0], regrets=bests[0][1])


def evidence():
    # Enumerating integer time assignments also checks that the reported interval is attainable.
    rules = [(0,1,1,3),(1,2,2,4),(0,2,6,7),(2,3,0,2),(0,3,2,4),(1,3,5,7),(0,2,3,4),(1,2,0,1)]
    weights = [1,1,1,1,2,2,3,1]
    groups = {}
    for b,c,d in itertools.product(range(10), repeat=3):
        times = [0,b,c,d]
        lost = tuple(i for i,(u,v,lo,hi) in enumerate(rules) if not lo<=times[v]-times[u]<=hi)
        groups.setdefault(lost,[]).append(d-b)
    key = min((sum(weights[i] for i in lost),len(lost)) for lost in groups)
    kept = sorted(k for k in groups if (sum(weights[i] for i in k),len(k))==key)
    vals = [v for k in kept for v in groups[k]]
    return dict(loss=list(key), repairs=[''.join(chr(65+i) for i in k) for k in kept], interval=[min(vals),max(vals)])


def diagnoses():
    parents = [[],[0],[0],[1],[1,2],[2],[3,4],[4,5],[6,7]]
    assignments = []
    for bits in itertools.product(range(2),repeat=9):
        if any(bits[p]>bits[i] for i,ps in enumerate(parents) for p in ps):
            continue
        if bits[0] or not bits[8]:
            continue
        if sum(bits[i]!=obs for i,obs in [(1,0),(3,1),(4,0),(6,0),(7,1)]) > 1:
            continue
        assignments.append(bits)
    counts = [sum(x[i] for x in assignments) for i in range(9)]
    scores = [max(c,len(assignments)-c) for c in counts]
    return dict(compatible=len(assignments), affected=counts, probes=[chr(65+i) for i,s in enumerate(scores) if s==min(scores)])


ORACLES = dict(Q51=bracelets, Q52=race, Q53=tilings, R51=randomization, R52=transport,
               A51=recovery, D51=planning, G51=evidence, P51=diagnoses)


class ReferenceTests(unittest.TestCase):
    def test_policy_requires_working_branches_and_optimality(self):
        from v5_policy import ANSWER, grade_policy
        budget, tree = ANSWER['budget'], ANSWER['tree']
        self.assertEqual(budget, 9)
        self.assertEqual([c['ok'] for c in grade_policy(ANSWER)], [True]*4)
        # One redundant query keeps every diagnosis correct, but costs more.
        redundant = dict(budget=budget, tree=[0, tree, tree])
        self.assertEqual([c['ok'] for c in grade_policy(redundant)], [True, True, True, False])
        for invalid in (None, True, [2,0], [7,0,1], [1,tree,False]):
            self.assertFalse(any(c['ok'] for c in grade_policy(dict(tree=invalid))))
        broken = dict(budget=budget, tree=[tree[0], tree[1], 0])
        self.assertFalse(grade_policy(broken)[-1]['ok'])

    def test_invalid_answers_score_zero_without_aborting(self):
        from studio_challenge import TASKS, grade
        frontier = next(t for t in TASKS if t['id'] == 'A52')
        for answer in ('[invalid', '[' * 2000 + ']' * 2000, '{}', None):
            self.assertFalse(any(c['ok'] for c in grade(frontier, answer)))

    def test_published_keys(self):
        from studio_challenge import TASKS
        by_id = {t['id']: t for t in TASKS}
        for code, solve in ORACLES.items():
            with self.subTest(code=code):
                self.assertEqual(by_id[code]['expected'], solve())
