"""Recompute each published 6.0 inference key using only the standard library."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from functools import cache
from itertools import combinations, permutations, product
import json
from math import gcd
import unittest

from v6_inference import TASKS


def splitting_game():
    @cache
    def solve(heaps):
        if not heaps:
            return True, 0, [], 1  # The player who took the last stone has lost.
        children = set()
        for i, n in enumerate(heaps):
            rest = heaps[:i] + heaps[i + 1:]
            for amount in (1, 3):
                if n >= amount:
                    remaining = rest + ((n - amount,) if n > amount else ())
                    children.add(tuple(sorted(remaining)))
            for left in range(1, n):
                right = n - 2 - left
                if left < right:
                    children.add(tuple(sorted(rest + (left, right))))
        wins = any(not solve(child)[0] for child in children)
        candidates = [child for child in children if solve(child)[0] != wins]
        depth = (min if wins else max)(solve(child)[1] for child in candidates)
        best = sorted(child for child in candidates if solve(child)[1] == depth)
        return wins, depth + 1, list(map(list, best)), sum(solve(child)[3] for child in best)

    wins, depth, moves, paths = solve((6, 7, 8))
    return dict(first_win=wins, plies=depth, next_states=moves, lines=paths)


def matrices():
    raw, histogram, eligible = 0, Counter(), []
    for a, b, c, d in product(range(12), repeat=4):
        if (2*a + 4*b + 6*c + 8*d) % 12 != 6 or (3*a + 9*b + 6*c) % 12 != 9:
            continue
        if (a + b + 3*c + 3*d) % 12 != 1:
            continue
        raw += 1
        if gcd(a*d - b*c, 12) == 1:
            z = (a + b + 3*c + 7*d) % 12
            histogram[z] += 1
            if z == 9:
                eligible.append([a, b, c, d])
    a, b, c, d = min(eligible)
    inputs = [[x, y] for x, y in product(range(12), repeat=2)
              if (a*x + b*y) % 12 == 4 and (c*x + d*y) % 12 == 7]
    [solution] = inputs
    return dict(raw=raw, histogram=sorted(map(list, histogram.items())), witness=min(eligible), input=solution)


def knowledge():
    pairs = list(combinations(range(2, 19), 2))
    observations = {(a, b): (a*b, a+b, b-a) for a, b in pairs}

    def announce(worlds, speaker, knows):
        counts = Counter(observations[w][speaker] for w in worlds)
        return {w for w in worlds if (counts[observations[w][speaker]] == 1) == knows}

    states = [set(pairs)]
    for knows in (False, True):
        for speaker in range(3):
            states.append(announce(states[-1], speaker, knows))
    joint = set.intersection(*(announce(pairs, speaker, False) for speaker in range(3)))
    parallel = [len(joint)]
    for speaker in range(3):
        joint = announce(joint, speaker, True)
        parallel.append(len(joint))
    return dict(counts=list(map(len, states[1:])), after_four=sorted(map(list, states[4])),
                final=sorted(map(list, states[-1])), parallel=parallel)


def prefix_codes():
    @cache
    def trees(prefix, leaves):
        if '111' in prefix or leaves > 2 ** (6 - len(prefix)):
            return ()
        if leaves == 1:
            return [(prefix,)]
        return [left + right for n in range(1, leaves)
                for left in trees(prefix + '0', n) for right in trees(prefix + '1', leaves - n)]

    weights = [[4, 1, 4, 4, 1, 2, 1, 2, 1, 2], [1, 2, 2, 4, 1, 4, 4, 1, 2, 1]]
    tables = []
    for words in trees('', 10):
        lengths = [len(word) + word.count('1') for word in words]
        costs = [sum(n*c for n, c in zip(row, lengths)) for row in weights]
        tables.append((max(costs), sum(costs), list(words), costs))
    worst, total, code, costs = min(tables)
    ways = [sum(row[0] == worst for row in tables), sum(row[:2] == (worst, total) for row in tables)]
    return dict(feasible=len(tables), objective=[worst, total], ways=ways, words=code, costs=costs)


def reconstruction():
    remaining = Counter('AB BC CA AD DB BC CD DA AB BA AC CD DA'.split())

    def paths(word):
        if len(word) == 14:
            yield word
            return
        for letter in 'ABCD':
            pair = word[-1] + letter
            if remaining[pair]:
                remaining[pair] -= 1
                yield from paths(word + letter)
                remaining[pair] += 1

    raw = list(paths('A'))
    kept = [word for word in raw if 'BCA' not in word and not word.startswith('ACB')]
    counts = Counter(sum(x == y for x, y in zip(word, word[2:])) for word in kept)
    return dict(raw=len(raw), count=len(kept), histogram=sorted(map(list, counts.items())),
                ranked=[kept[i - 1] for i in (3, 20, 45)])


def competing_risks():
    at_risk = 25
    survival = naive = F(1)
    a_total = b_total = F(0)
    rows = [(3, 1, 1), (2, 4, 0), (1, 1, 2), (5, 1, 1), (1, 1, 1)]
    for day, (a, b, censored) in enumerate(rows, 1):
        a_total += survival * a / at_risk
        b_total += survival * b / at_risk
        survival *= F(at_risk - a - b, at_risk)
        naive *= F(at_risk - a, at_risk)
        at_risk -= a + b + censored
        if day == 3:
            prior, active = a_total, survival
    return dict(incidence=[str(a_total), str(b_total)], survival=str(survival),
                naive=str(1 - naive), conditional=str((a_total - prior) / active))


def stopping_bias():
    passed = sample_size = estimate = selected = F(0)
    # Unused suffixes marginalize to one for an early stop.
    for outcomes in product((0, 1), repeat=9):
        weight = F(2 ** outcomes.count(0), 3 ** 9)
        for n, lower, upper in [(3, 0, 3), (6, 1, 5), (9, 5, 6)]:
            successes = sum(outcomes[:n])
            if lower < successes < upper:
                continue
            sample_size += n * weight
            estimate += F(successes, n) * weight
            if successes >= upper:
                passed += weight
                selected += F(successes, n) * weight
            break
    return dict(pass_prob=str(passed), mean_n=str(sample_size), estimate=str(estimate),
                selected=str(selected / passed))


def clusters():
    schools = [(10, 8), (30, 2), (20, 8), (10, 5), (40, 17), (10, 3)]
    population = sum(n for n, _ in schools)

    def means(indices):
        n = sum(schools[i][0] for i in indices)
        y = sum(schools[i][1] for i in indices)
        rates = [F(schools[i][1], schools[i][0]) for i in indices]
        return F(y, n), sum(rates)/len(rates), F(2*y, population)

    def differences(treated):
        return [a - b for a, b in zip(means(treated), means(set(range(6)) - set(treated)))]

    obs = differences((0, 1, 3))
    distribution = [differences(selection) for selection in combinations(range(6), 3)]
    tails = [sum(abs(row[i]) >= abs(value) for row in distribution) for i, value in enumerate(obs)]
    return dict(pooled=str(obs[0]), cluster=str(obs[1]), ht=str(obs[2]), tails=tails)


def backdoor():
    # In the ancestral graph, marry co-parents and test undirected reachability.
    parents = defaultdict(set)
    for parent, child in 'AX BY AC BC CD HD HY EX FE FY GX GF XY'.split():
        if parent != 'X':
            parents[child].add(parent)

    def separated(given):
        ancestors = set('XY') | given
        pending = list(ancestors)
        while pending:
            new = parents[pending.pop()] - ancestors
            ancestors.update(new)
            pending.extend(new)
        neighbors = defaultdict(set)
        for child in ancestors:
            for a, b in combinations((parents[child] | {child}) - given, 2):
                neighbors[a].add(b)
                neighbors[b].add(a)
        reached = {'X'}
        pending = ['X']
        while pending:
            new = neighbors[pending.pop()] - reached
            reached.update(new)
            pending.extend(new)
        return 'Y' not in reached

    sets = [set(group) for n in range(9) for group in combinations('ABCDEFGH', n) if separated(set(group))]
    minimal = [''.join(sorted(s)) for s in sets if not any(t < s for t in sets)]
    damaged = [[s for s in sets if not separated(s | {extra})] for extra in 'CD']
    return dict(sizes=[sum(len(s) == n for s in sets) for n in range(9)], minimal=sorted(minimal),
                broken=list(map(len, damaged)), smallest=[''.join(sorted(items[0])) for items in damaged])


def bayes():
    rates = [F(1, 5), F(1, 2), F(4, 5)]
    losses = [(0, 5, 7), (4, 1, 3), (8, 2, 0)]
    weights = [p * (1-p) * prior for p, prior in zip(rates, [1, 2, 1])]
    posterior = [w / sum(weights) for w in weights]

    def solve(mass, remaining):
        # Each branch carries its probability mass so its two risks can be added directly.
        stop, action = min((sum(w*c for w, c in zip(mass, row)), i) for i, row in enumerate(losses))
        if remaining:
            failure, left = solve([w*(1-p) for w, p in zip(mass, rates)], remaining - 1)
            success, right = solve([w*p for w, p in zip(mass, rates)], remaining - 1)
            risk = failure + success + sum(mass)/10
            if risk < stop:
                return risk, [left, right]
        return stop, action

    risk, policy = solve(posterior, 3)
    return dict(posterior=list(map(str, posterior)), stop=str(solve(posterior, 0)[0]), risk=str(risk), policy=policy)


def operations():
    letters = 'ABC'
    rows = [''.join(row) for row in permutations(letters)]
    [table] = [list(grid) for grid in product(rows, repeat=3)
               if grid[0][:2] == 'BA' and grid[1][2] == 'A' and all(len(set(col)) == 3 for col in zip(*grid))]

    @cache
    def parses(word, reverse):
        if len(word) == 1:
            return Counter(word)
        counts = Counter()
        for i in range(1, len(word)):
            for x, m in parses(word[:i], reverse).items():
                for y, n in parses(word[i:], reverse).items():
                    row, col = (y, x) if reverse else (x, y)
                    counts[table[letters.index(row)][letters.index(col)]] += m*n
        return counts

    return dict(table=table, old=[parses('ABACCBA', False)[x] for x in letters],
                new=[parses('ABACCBA', True)[x] for x in letters])


def cellular():
    def step(word, rule, transfer=False):
        result = []
        for i, bit in enumerate(word):
            neighborhood = word[i-1] + bit + word[(i+1) % len(word)]
            if transfer and i % 2:
                neighborhood = neighborhood[::-1]
            result.append(rule[int(neighborhood, 2)])
        return ''.join(result)

    strings = [format(n, '08b') for n in range(256)]
    [rule] = [r for r in strings if step('0010111', r) == '1111001' and step('1100010', r) == '0110111']
    first = step('11010011', rule, True)
    second = step(first, rule, True)
    pre = [s for s in strings if step(step(s, rule, True), rule, True) == '11110000']
    return dict(rule=rule, trace=[first, second], preimages=pre)


def preferences():
    training = [('1011', '0110'), ('0010', '0001'), ('1110', '0101'), ('0001', '1000'), ('0110', '1001')]
    choices = ['0010', '1110', '1011', '0011', '0001']

    def key(x, order, preferred):
        return tuple(x[i] != preferred[i] for i in order)

    rules = []
    for order, preferred in product(permutations(range(4)), product('01', repeat=4)):
        if not all(key(a, order, preferred) < key(b, order, preferred) for a, b in training):
            continue
        revised = list(preferred)
        revised[order[0]] = '1' if preferred[order[0]] == '0' else '0'
        priority = order[1:] + order[:1]
        winner = min(choices, key=lambda x: key(x, priority, revised))
        rules.append((order, preferred, winner))
    outcomes = Counter(winner for _, _, winner in rules)
    scores = defaultdict(list)
    for a, b in combinations([format(i, '04b') for i in range(16)], 2):
        groups = defaultdict(list)
        for order, preferred, winner in rules:
            groups[key(a, order, preferred) < key(b, order, preferred)].append(winner)
        objective = max(len(set(g)) for g in groups.values()), max(map(len, groups.values()))
        scores[objective].append([a, b])
    best = min(scores)
    return dict(models=len(rules), winners=[outcomes[c] for c in choices], objective=list(best),
                ways=len(scores[best]), probe=min(scores[best]))


def rewrites():
    labels = 'ABC'
    choices = [''.join(w) for n in (1, 2, 3) for w in product(labels, repeat=n)]
    samples = [('ACB', 'ABBCA'), ('CBA', 'BCAAB'), ('BCA', 'CABAB')]

    def expand(text, rules):
        return ''.join(rules[labels.index(x)] for x in text)

    [rules] = [r for r in permutations(choices, 3) if all(expand(x, r) == y for x, y in samples)]
    reverse = [s[::-1] for s in rules]
    word = 'CAB'
    for n in range(1, 16):
        word = expand(word, rules if n % 2 else reverse)
    counts = [sum(word.startswith(p, i) for i in range(len(word))) for p in ('AB', 'BC', 'ABA', 'CAC')]
    return dict(rules=list(rules), counts=[word.count(x) for x in labels], patterns=counts, ends=[word[:12], word[-12:]])


def grammar():
    nouns, verbs, suffixes = 'KLPR', 'svz', 'abcd'
    samples = [('KsLa', '鹿追狐'), ('PvRc', '猫不推鹤'), ('LzPd', '鹿看猫'), ('RsKb', '鹤不追狐'),
               ('RvPa', '猫推鹤'), ('KzRc', '狐不看鹤'), ('LsPb', '猫不追鹿')]

    def translate(text, lexicon, flags, transfer=False):
        a, v, b, mark = text
        swap, negate = flags[suffixes.index(mark)]
        if transfer:
            swap ^= a in 'KL'
            negate ^= v == 'v'
        if swap:
            a, b = b, a
        return lexicon[a] + ('不' if negate else '') + lexicon[v] + lexicon[b]

    candidates = []
    meanings = list(product((False, True), repeat=2))
    for names, actions, flags in product(permutations('狐鹿猫鹤'), permutations('追推看'), permutations(meanings)):
        lexicon = dict(zip(nouns + verbs, names + actions))
        errors = [[i, actual] for i, (s, y) in enumerate(samples, 1)
                  if (actual := translate(s, lexicon, flags)) != y]
        if len(errors) == 1:
            candidates.append((lexicon, flags, errors[0]))
    [(lexicon, flags, repair)] = candidates
    outputs = [translate(s, lexicon, flags, True) for s in ('RvLc', 'KsPb', 'PzLd')]
    inverse = [''.join(s) for s in product(nouns, verbs, nouns, suffixes) if translate(s, lexicon, flags, True) == '鹿推狐']
    return dict(repair=repair, flags=list(map(list, flags)), transfer=outputs, inverse=sorted(inverse))


SOLVERS = dict(N61=splitting_game, N62=matrices, N63=knowledge, N64=prefix_codes, N65=reconstruction,
               R61=competing_risks, R62=stopping_bias, R63=clusters, R64=backdoor, R65=bayes,
               A61=operations, A62=cellular, A63=preferences, A64=rewrites, A65=grammar)


class InferenceKeys(unittest.TestCase):
    def test_all_published_answers(self):
        self.assertCountEqual([task['id'] for task in TASKS], SOLVERS.keys())
        for task in TASKS:
            with self.subTest(code=task['id']):
                self.assertEqual(task['expected'], SOLVERS[task['id']]())

    def test_grader_preserves_partial_credit(self):
        from studio_challenge import grade
        for task in TASKS:
            with self.subTest(code=task['id']):
                expected = task['expected']
                self.assertTrue(all(c['ok'] for c in grade(task, json.dumps(expected))))
                for field in expected:
                    altered = {**expected, field: None}
                    checks = grade(task, json.dumps(altered))
                    self.assertEqual([c['label'] for c in checks if not c['ok']], [field])
