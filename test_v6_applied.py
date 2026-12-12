"""Independent worked solutions for the fixed MAH-6.0 applied tasks."""
from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations, permutations, product
import json
import re
import unittest

from v6_applied import TASKS


def config():
    layers = [
        dict(workers=6, timeout=30, debug=False),
        dict(workers=8, timeout=15, debug=True),
        dict(workers=None, debug=False),
        dict(workers=0, timeout=0),
    ]
    def launch(order):
        current = dict(layers[0])
        buggy = current.copy()
        for layer in order:
            for field, value in layer.items():
                current[field] = layers[0][field] if value is None else value
                buggy[field] = value or buggy[field]
        return current, buggy

    def pool(data):
        return data['workers'] or min(12, 2 * 5)

    outcomes = Counter()
    for size in range(4):
        for selected in permutations(layers[1:], size):
            intended, actual = launch(selected)
            outcomes[sum(intended[key] != actual[key] for key in intended)] += 1
    current, buggy = launch(layers[1:])
    return dict(intended=list(current.values()), running=list(buggy.values()),
                pools=[pool(current), pool(buggy)], histogram=[outcomes[i] for i in range(4)])


def windows():
    events = [('A', 6, 2), ('B', 2, 3), ('A', 13, 4), ('B', 11, 5), ('A', 3, 7),
              ('B', 17, 8), ('A', 8, 9), ('A', 21, 10), ('B', 15, 11), ('B', 26, 12),
              ('B', 19, 13), ('A', 24, 14), ('A', 16, 15)]
    watermark = -2
    maxima = dict(A=0, B=0)
    pending = Counter()
    dropped, emissions = [], []
    for i, (partition, timestamp, value) in enumerate(events, 1):
        end = timestamp // 5 * 5 + 5
        if end <= watermark:
            dropped.append(i)
        else:
            pending[end] += value
        maxima[partition] = max(maxima[partition], timestamp)
        watermark = min(maxima.values()) - 2
        for boundary in sorted(list(pending)):
            if boundary <= watermark:
                emissions.append([i, boundary, pending.pop(boundary)])
    return dict(dropped=dropped, emitted=emissions, watermark=watermark,
                pending=[list(item) for item in sorted(pending.items())])


def ci_selection():
    # Each signature is the set of failing CI jobs. A clean release has the empty signature.
    jobs = ['ABF', 'BCD', 'ACE', 'DEF', 'BDE', 'ACF', 'CDF', 'AEB', 'BDF']
    costs = [4, 3, 5, 4, 2, 2, 3, 4, 3]
    results = []
    for n in range(1, len(jobs) + 1):
        for chosen in combinations(range(len(jobs)), n):
            signatures = [''.join(str(j + 1) for j in chosen if fault in jobs[j]) for fault in 'ABCDEF']
            if len(set(signatures + [''])) == 7:
                results.append(((sum(costs[j] for j in chosen), n), ''.join(str(j + 1) for j in chosen), signatures))
    key, _, signatures = min(results)
    return dict(feasible=len(results), objective=list(key), plans=[p for k, p, _ in results if k == key],
                signatures=signatures)


def snapshots():
    # Merge three ordered streams by assigning each operation a unique position.
    distribution = Counter()
    positions = range(9)
    for a in combinations(positions, 3):
        remaining = [i for i in positions if i not in a]
        for b in combinations(remaining, 3):
            state = [0, 0, 0]
            reads = {}
            offsets = Counter()
            for i in positions:
                worker = 'A' if i in a else 'B' if i in b else 'C'
                target = 'ABC'.index(worker)
                step = offsets[worker]
                if step == 0:
                    reads[worker] = state[(target + 1) % 3]
                elif step == 1:
                    state[target] = 1 + reads[worker]
                else:
                    reads[worker] = state[(target + 2) % 3]
                offsets[worker] += 1
            if reads['B'] == 1 and reads['A'] > 0:
                distribution[''.join(map(str, state))] += 1
    return dict(traces=sum(distribution.values()), states=sorted(distribution),
                counts=[distribution[s] for s in sorted(distribution)],
                forced=[i for i in range(3) if len({s[i] for s in distribution}) == 1])


def rollout():
    # Check both the steady state and the compatibility contract with the previous release.
    def safe(versions):
        writer, reader, cache, analytics = versions
        return (writer <= reader and reader <= cache + 1 and cache <= analytics + 1
                and analytics <= writer + 1 and cache <= writer + 1 and writer <= analytics)
    def visit(state, path, cost):
        if state == [2] * 4:
            yield cost, path
            return
        for i, code in enumerate('WRCA'):
            if state[i] >= 2:
                continue
            following = state.copy()
            following[i] += 1
            if not safe(following):
                continue
            # Rollback may lower any one nonzero component by exactly one version.
            exposure = 0
            for j, version in enumerate(following):
                if version:
                    rollback = following.copy()
                    rollback[j] -= 1
                    if not safe(rollback):
                        exposure += [7, 4, 2, 5][j]
            yield from visit(following, path + code, cost + exposure)
    candidates = list(visit([0] * 4, '', 0))
    minimum = min(c for c, _ in candidates)
    paths = sorted(p for c, p in candidates if c == minimum)
    return dict(legal=len(candidates), risk=minimum, ways=len(paths), path=paths[0],
                mandatory=[i + 1 for i in range(8) if len({p[i] for p in paths}) == 1])


def tickets():
    departures = [0, 35, 60, 90, 120, 165, 210, 295, 300]
    def visit(index, used, path, cost):
        if index == len(departures):
            yield cost, path
            return
        for code, span, price in [('S', 1, 4), ('M', 60, 7), ('L', 120, 10)]:
            if code == 'L' and used:
                continue
            expiry = departures[index] + span
            after = next((i for i, t in enumerate(departures) if t >= expiry), len(departures))
            yield from visit(after, used or code == 'L', path + [code + str(index + 1)], cost + price)
    plans = list(visit(0, False, [], 0))
    best = min(c for c, _ in plans)
    winners = sorted(p for c, p in plans if c == best)
    return dict(cost=best, ways=len(winners), first=winners[0], last=winners[-1])


def roster():
    prefs = [[3, 2, 4], [6, 1, 3], [1, 5, 7], [3, 7, 2], [6, 4, 5], [1, 4, 6], [1, 5, 4]]
    plans = []
    for shift in product(range(3), repeat=7):
        if sorted(Counter(shift).values()) != [2, 2, 3] or any(a == b for a, b in zip(shift, shift[1:] + shift[:1])):
            continue
        if shift[0] == 2 or shift[3] == 1 or shift[6] == 0:
            continue
        penalties = [sum(p[j] for p, k in zip(prefs, shift) if k == j) for j in range(3)]
        plans.append(((max(penalties), sum(penalties)), ''.join('ABC'[j] for j in shift), penalties))
    key, schedule, loads = min(plans)
    return dict(feasible=len(plans), objective=list(key), ways=sum(k == key for k, _, _ in plans),
                roster=schedule, loads=loads)


def pantry():
    demand = [2, 1, 3, 1, 2, 2]
    plans = []
    for orders in product('0AB', repeat=len(demand)):
        stock, cost, waste, left = [], 0, 0, []
        for day, (order, need) in enumerate(zip(orders, demand)):
            if order == 'A':
                stock += [day + 1] * 3
                cost += 5
            elif order == 'B':
                stock += [day + 2] * 5
                cost += 8
            if not need <= len(stock) <= 6:
                break
            stock = sorted(stock)[need:]
            expired = [t for t in stock if t == day or day == 5]
            waste += len(expired)
            stock = [t for t in stock if t > day and day < 5]
            left.append(len(stock))
        else:
            plans.append(((cost, waste), ''.join(orders), left))
    key, orders, stock = min(plans)
    return dict(objective=list(key), ways=sum(k == key for k, _, _ in plans), orders=orders, stock=stock)


def storage():
    # Enumerate only trajectories that meet the physical and terminal constraints.
    price = [6, 2, 3, 8, 5, 1, 7, 9]
    demand = [2, 1, 2, 3, 1, 1, 3, 2]
    def visit(t, level, flows, imports):
        if t == len(price):
            if level == 2:
                total = sum(p * g for p, g in zip(price, imports)) + 6 * max(imports)
                yield (total, sum(map(abs, flows))), flows, imports
            return
        for flow in range(-2, 3):
            grid = demand[t] + flow
            if not 0 <= level + flow <= 4 or not 0 <= grid <= 4:
                continue
            if flows and flow * flows[-1] < 0:
                continue
            yield from visit(t + 1, level + flow, flows + [flow], imports + [grid])
    plans = list(visit(0, 2, [], []))
    key, flows, imports = min(plans)
    return dict(feasible=len(plans), objective=list(key), ways=sum(k == key for k, _, _ in plans),
                flows=flows, grid=imports)


def allocation():
    values = [[7, 3, 4, 1, 8, 5, 4, 3, 9], [4, 7, 2, 8, 2, 6, 7, 4, 6], [6, 4, 8, 3, 5, 3, 7, 9, 1]]
    candidates = []
    for labels in product(range(3), repeat=9):
        if any(labels.count(i) != 3 for i in range(3)) or labels[1] == labels[6] or labels[4] != labels[7]:
            continue
        bundles = [[j for j, k in enumerate(labels) if k == i] for i in range(3)]
        own = [sum(vals[g] for g in bundle) for vals, bundle in zip(values, bundles)]
        if all(u >= sum(sorted(vals[g] for g in other)[:2])
               for u, vals in zip(own, values) for other in bundles):
            candidates.append((sorted(own), ''.join('ABC'[i] for i in labels), own))
    target = max(t for t, _, _ in candidates)
    winners = sorted((plan, own) for score, plan, own in candidates if score == target)
    return dict(fair=len(candidates), vector=target, ways=len(winners), plan=winners[0][0], utility=winners[0][1])


def timetables():
    # Each field has its own business-effective clock and publication clock.
    records = [('A', 1, 1, 25, '东', 80), ('B', 5, 3, None, '西', 60), ('C', 4, 6, 28, '南', None),
               ('D', 8, 5, 32, '北', None), ('E', 5, 7, None, '东', 50), ('F', 3, 8, 23, None, 90)]
    def as_of(service, cutoff):
        applicable = sorted((r for r in records if r[1] <= service and r[2] <= cutoff
                             and not (r[0] == 'E' and cutoff >= 9)), key=lambda r: (r[1], r[2]))
        result = {k: (row[0], row[k]) for row in applicable for k in (3, 4, 5) if row[k] is not None}
        return [v for _, v in result.values()], ''.join(k for k, _ in result.values())
    values, sources = zip(*(as_of(*query) for query in [(6, 5), (6, 8), (6, 9), (8, 9)]))
    return dict(plans=list(values), sources=list(sources), sold=None)


def archives():
    allowed = ['125', '234', '134', '127', '456', '456', '567']
    worlds = [w for w in permutations('1234567') if all(x in domain for x, domain in zip(w, allowed))
              and w[0] < w[2] and abs(int(w[4]) - int(w[5])) == 1 and w[3] != '2']
    possible = [''.join(sorted(set(column))) for column in zip(*worlds)]
    owners = ['南北东西南北东'[int(w[1]) - 1] for w in worlds]
    return dict(worlds=len(worlds), matches=possible, certain=''.join(c for c, p in zip('ABCDEFG', possible)
                                                                        if len(p) == 1),
                owner=owners[0] if len(set(owners)) == 1 else None)


def verdict(values):
    return True if all(values) else False if not any(values) else None


def rounding():
    def counts(size, displayed):
        return [n for n in range(size + 1) if (200 * n + size) // (2 * size) == displayed]
    possibilities = [(n, a, b) for n in range(34, 67) for a in counts(n, 61) for b in counts(100 - n, 39)]
    totals = [a + b for _, a, b in possibilities]
    tests = [(n == 50, a > b, 100 * (a * (100 - n) - b * n) > 22 * n * (100 - n), a + b > 50)
             for n, a, b in possibilities]
    return dict(sizes=sorted({n for n, _, _ in possibilities}), total=[min(totals), max(totals)],
                claims=[verdict(values) for values in zip(*tests)])


def supports():
    evidence = ['ABD', 'BCE', 'AEF', 'AC', 'BEF', 'CDE', 'BCF', 'DEF', 'ADF']
    target = dict(zip('ABCDEF', [1, 0, 1, 0, 1, 0]))
    observed = [sum(target[k] for k in row) for row in evidence]
    # Every false conclusion must violate at least one record in a sufficient set.
    alternatives = []
    for bits in product(range(2), repeat=6):
        if bits[0] + bits[3] == 1:
            continue
        outcome = dict(zip('ABCDEF', bits))
        alternatives.append({i for i, row in enumerate(evidence) if sum(outcome[k] for k in row) != observed[i]})
    minimal = []
    for n in range(1, len(evidence) + 1):
        for use in combinations(range(len(evidence)), n):
            if any(set(m) <= set(use) for m in minimal):
                continue
            if all(d.intersection(use) for d in alternatives):
                minimal.append(use)
    shortest = [m for m in minimal if len(m) == len(minimal[0])]
    return dict(minimal=len(minimal), sizes=sorted([list(x) for x in Counter(map(len, minimal)).items()]),
                shortest=[''.join(str(i + 1) for i in m) for m in shortest],
                essential=sorted(i + 1 for i in set.intersection(*map(set, minimal))))


def sources():
    support = ['AB', 'CD', 'EF', 'AX', 'BY', 'CE', 'DF', 'XY']
    oppose = ['AC', 'BD', 'EX', 'FY', 'AF', 'CX']
    def strength(reports, x, y):
        primary = [set(report.replace('X', x).replace('Y', y)) for report in reports]
        for n in reversed(range(1, len(reports) + 1)):
            if any(all(a.isdisjoint(b) for a, b in combinations(batch, 2)) for batch in combinations(primary, n)):
                return n
    worlds = [(x + y, strength(support, x, y), strength(oppose, x, y))
              for x, y in product('ACG', 'BDG') if x != y]
    return dict(positive=[p for _, p, _ in worlds], negative=[n for _, _, n in worlds],
                confirmed=[w for w, p, n in worlds if p >= 3 and n < 3],
                disputed=[w for w, p, n in worlds if p >= 3 and n >= 3],
                claim=verdict([p >= 3 and n < 3 for _, p, n in worlds]))


def departures():
    local = datetime(2028, 3, 1, 0, 25)
    local = local - timedelta(minutes=50) + timedelta(minutes=15)
    cutoff = local - timedelta(minutes=25)
    utc = local - timedelta(hours=5, minutes=45)
    arrival = utc + timedelta(hours=6, minutes=35)
    return dict(public=f'{cutoff.month}月{cutoff.day}日 {cutoff:%H:%M}停止登机，{local:%H:%M}起飞。',
                utc=[t.strftime('%m-%d %H:%M') for t in [utc - timedelta(minutes=25), utc, arrival]],
                destination=(arrival - timedelta(hours=3, minutes=30)).strftime('%m-%d %H:%M'))


def index_cards():
    names = ['El faro', 'Árbol y río', 'La casa de Ana', 'El árbol', 'Los faros',
             'Una casa', 'Un faro', 'Lágrimas', 'El río', 'La Casa', 'La casa']
    articles = {'el', 'la', 'los', 'las'}
    accents = str.maketrans('áéíóú', 'aeiou')
    index = {}
    duplicates = []
    for i, name in enumerate(names, 1):
        words = name.lower().translate(accents).split()
        key = ' '.join(words[1:] if words[0] in articles else words)
        if key in index:
            duplicates.append(index[key])
        index[key] = i
    ids = [index[word] for word in sorted(index)]
    return dict(kept=ids, dropped=sorted(duplicates), headings=[names[i - 1] for i in ids[:4]],
                initials=''.join(key[0] for key in sorted(index)))


def proofreading():
    source = '旧港站到旧港需20分。【旧港站】仍显示旧港站，北站到新港只需20分钟。旧港站北站台见【20分】。'
    rules = {'旧港站': '北站', '旧港': '新港', '北站': '北总站', '20分': '18分', '20分钟': '18分钟', '新港': '南港'}
    pattern = re.compile('【[^】]*】|' + '|'.join(sorted(rules, key=len, reverse=True)))
    edits = []

    def apply(match):
        word = match[0]
        if word in rules:
            edits.append([match.start(), match.end(), rules[word]])
            return rules[word]
        return word

    revised = pattern.sub(apply, source)
    return dict(copy=revised, edits=edits, counts=[sum(change == new for _, _, change in edits)
                                                   for new in rules.values()])


def registration():
    # Each entry is (code, on wait list, has a pass, language, party size).
    registrations = [('M8', True, True, 'fr', 2), ('K2', False, False, 'en', 1),
                     ('R1', False, True, 'en', 3), ('A5', True, False, 'fr', 1),
                     ('B6', False, True, 'fr', 2), ('X3', False, False, 'fr', 3),
                     ('C9', True, True, 'en', 1), ('D7', False, True, 'en', 2)]
    cancellations = {'B6'}
    promoted = {'M8', 'A5'}
    waived = {'K2', 'C9'}
    remaining = 7
    accept, queue, reject = [], [], []
    totals = Counter()
    for code, wait, paid, lang, count in registrations:
        if code in cancellations:
            continue
        if not paid and code not in waived:
            reject.append(code)
        elif (wait and code not in promoted) or count > remaining:
            queue.append(code)
        else:
            remaining -= count
            totals[lang] += count
            accept.append(code)
    return dict(admit=accept, queue=queue, blocked=reject, notice=f"法语{totals['fr']}人、英语{totals['en']}人，余{remaining}席。")


def subtitles():
    parts = ['雨停后', '我们', '沿着', '石阶', '来到', '旧码头', '只见', '远处', '一艘', '白帆船', '正', '缓缓', '靠岸']
    durations = [5, 3, 3, 2, 2, 6, 2, 3, 3, 5, 1, 3, 5]
    candidates = []
    allowed = set(range(1, len(parts))) - {3, 9, 11}
    for breaks in combinations(sorted(allowed), 3):
        spans = list(zip((0,) + breaks, breaks + (len(parts),)))
        lines = [''.join(parts[start:end]) for start, end in spans]
        lengths = list(map(len, lines))
        times = [sum(durations[start:end]) for start, end in spans]
        if any(size > 11 or not 4 <= t <= 16 for size, t in zip(lengths, times)):
            continue
        cost = (max(lengths), sum((t - 10) ** 2 for t in times))
        candidates.append((cost, list(breaks), lines, times))
    best, breaks, lines, times = min(candidates)
    return dict(feasible=len(candidates), objective=list(best), ways=sum(c[0] == best for c in candidates),
                breaks=breaks, lines=lines, durations=times)


SOLVERS = dict(P61=config, P62=windows, P63=ci_selection, P64=snapshots, P65=rollout,
               D61=tickets, D62=roster, D63=pantry, D64=storage, D65=allocation,
               G61=timetables, G62=archives, G63=rounding, G64=supports, G65=sources,
               I61=departures, I62=index_cards, I63=proofreading, I64=registration, I65=subtitles)


class AppliedKeys(unittest.TestCase):
    def test_all_published_answers(self):
        self.assertCountEqual([t['id'] for t in TASKS], SOLVERS)
        for task in TASKS:
            with self.subTest(code=task['id']):
                self.assertEqual(task['expected'], SOLVERS[task['id']]())

    def test_grader_checks_each_field_including_null(self):
        from studio_challenge import grade
        for task in TASKS:
            with self.subTest(code=task['id']):
                expected = task['expected']
                self.assertTrue(all(c['ok'] for c in grade(task, json.dumps(expected))))
                for key in expected:
                    missing = expected.copy()
                    del missing[key]
                    for obj in (missing, {**expected, key: {}}):
                        failed = [c['label'] for c in grade(task, json.dumps(obj)) if not c['ok']]
                        self.assertEqual(failed, [key])
