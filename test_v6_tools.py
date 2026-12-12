"""Recompute the hidden answers from source records, then exercise the tool protocol."""
from itertools import combinations, permutations, product
import json
import unittest

from general_v3_measure import TOOL_TURNS
from studio_challenge_tools import CaseSession
from test_challenge import actions
from v6_tools import TOOLS


def refund(docs):
    sale = docs['sale']
    rows = sale['行序']
    prices = sale['原价分']
    coupon = sale['整单券分']
    totals = [divmod(price * coupon, sum(prices)) for price in prices]
    shares = [whole for whole, _ in totals]
    ranking = sorted(range(len(rows)), key=lambda i: (totals[i][1], rows[i]), reverse=True)
    for i in ranking[:coupon - sum(shares)]:
        shares[i] += 1

    active = set()
    events = docs['returns']['记录'] + docs['corrections']['追加记录']
    for date, line, flag in sorted(events):
        if date <= docs['r37']['审核截止日']:
            if flag:
                active.add(line)
            else:
                active.discard(line)
    kept = [i for i, line in enumerate(rows) if line not in active]
    retained = sum(prices[i] for i in kept)
    clawback = sum(shares[i] for i in kept) if retained < 350 else 0
    kept_net = sum(prices[i] - shares[i] for i in kept)
    paid = sum(prices) - coupon - kept_net - clawback
    returned = ''.join(sorted(active))
    due = paid - docs['refund']['values']['paid']
    return dict(returned=returned, paid=paid), dict(shares=shares, returned=returned, clawback=clawback, due=due)


def warehouses(docs):
    bids = docs['bids']
    offers = {key: dict(zip(bids['仓库'], bids[key])) for key in ('容量', '租金')}
    for turn, site, key, value in docs['amend']['仅将本轮更正覆盖到本轮报价']:
        if turn == docs['north']['轮次']:
            offers[key][site] = value
    scenarios = docs['closures']['每行是一个独立情景，所列仓库同时停运']
    feasible = {}
    for size in range(1, 5):
        for sites in combinations(bids['仓库'], size):
            if not set(sites).intersection('CF') or set('AD').issubset(sites):
                continue
            available = [sum(offers['容量'][site] for site in sites if site not in outage)
                         for outage in scenarios]
            if min(available) >= docs['terms4']['容量下限']:
                cost = sum(offers['租金'][site] for site in sites)
                feasible[''.join(sites)] = (cost, -min(available)), available
    best = min(objective for objective, _ in feasible.values())
    tied = sorted(plan for plan, (score, _) in feasible.items() if score == best)
    plan = tied[0]
    return (dict(plan=plan, cost=best[0]),
            dict(feasible=len(feasible), tied=tied, plan=plan, capacities=feasible[plan][1]))


def recycling(docs):
    limits = docs['stations']['满产定额']
    inputs = docs['stations']['固定外供量']
    matrix = docs['flow']['行是来源工位，列是接收工位，按A到E排列，数字为满产时的输送量']
    amount = docs['supply']['本批新增外供总量']

    def stabilize(extra):
        output = limits
        # A nonincreasing integer vector can strictly decrease at most sum(limits) times.
        for turn in range(sum(limits) + 1):
            received = [x + y for x, y in zip(inputs, extra)]
            for row, production, limit in zip(matrix, output, limits):
                for destination, flow in enumerate(row):
                    received[destination] += production * flow // limit
            updated = [min(q, cap) for q, cap in zip(received, limits)]
            if output == updated:
                return output, turn
            output = updated
        raise AssertionError('产量未收敛')

    baseline, _ = stabilize([0] * len(limits))
    candidates = []
    for extra in product(range(amount + 1), repeat=len(limits)):
        if sum(extra) == amount:
            output, turns = stabilize(extra)
            candidates.append((sum(output), list(extra), output, turns))
    best, second = sorted({row[0] for row in candidates}, reverse=True)[:2]
    _, extra, output, turns = min(row for row in candidates if row[0] == best)
    written = dict(extra=extra, output=output)
    return written, dict(baseline=baseline, **written, rounds=turns, runner_up=second)


def alignment(docs):
    left = docs['left']
    right = docs['right']
    first, last = docs['cal9']['偏移区间']
    tolerance = docs['pairing']['时间差上限']
    penalty = docs['pairing']['异标签附加损失']
    winners = []
    size = min(len(left['时间']), len(right['时间']))
    for count in range(size, -1, -1):
        # Each pair of ordered subsets determines exactly one monotone matching.
        for lrows in combinations(range(len(left['时间'])), count):
            for rrows in combinations(range(len(right['时间'])), count):
                pairs = tuple(zip(lrows, rrows))
                differences = [left['时间'][i] - right['时间'][j] for i, j in pairs]
                mismatch = sum(left['逐行标签'][i] != right['逐行标签'][j] for i, j in pairs)
                for shift in range(first, last + 1):
                    errors = [abs(diff - shift) for diff in differences]
                    if all(e <= tolerance for e in errors):
                        winners.append((sum(errors) + penalty * mismatch, shift, pairs))
        if winners:
            break
    loss, shift, pairs = min(winners)
    ties = [set(chosen) for score, _, chosen in winners if score == loss]

    def numbered(rows):
        return [[i + 1, j + 1] for i, j in sorted(rows)]

    written = dict(shift=shift, pairs=numbered(pairs))
    return written, dict(objective=[len(pairs), loss], ways=len(ties), forced=numbered(set.intersection(*ties)),
                         **written)


def procurement(docs):
    packs = docs['kits']['每包两种物料的数量']
    demand = docs['demand']
    prices = dict(zip(demand['情景'], docs['quotes5']['按情景顺序的两种物料增购单价']))
    prices.update(docs['quote_update']['按情景整行替换'])
    count = docs['risk']['订购包数']
    fee = docs['risk']['单件余料处理费']
    orders = []
    for order in product(range(count + 1), repeat=len(packs)):
        if sum(order) != count:
            continue
        stock = [sum(n * quantity for n, quantity in zip(order, column)) for column in zip(*packs)]
        base = sum(n * price for n, price in zip(order, docs['kits']['包价']))
        costs = []
        for name, needs in zip(demand['情景'], demand['需求']):
            total = base
            for available, need, price in zip(stock, needs, prices[name]):
                total += max(0, need - available) * price + max(0, available - need) * fee
            costs.append(total)
        weighted = sum(w * cost for w, cost in zip(demand['权重'], costs))
        orders.append((max(costs), weighted, list(order), costs))
    reserve, _, plan, costs = min(orders)
    tied = sum(worst == reserve for worst, *_ in orders)
    _, neutral = min((weighted, pack) for _, weighted, pack, _ in orders)
    return (dict(packs=plan, reserve=reserve),
            dict(packs=plan, costs=costs, tied=tied, risk_neutral=neutral))


def matching(docs):
    people = 'ABCDEF'
    projects = '123456'
    rankings = dict(zip(people, docs['students']['按学生A到F']))
    rankings.update(zip(projects, docs['projects']['按项目1到6']))
    for term, name, row in docs['updates']['每行是期号、志愿表所属方和替换后的完整排序，仅本期生效']:
        if term == 8:
            rankings[name] = row
    stable = {}
    for assignment in permutations(projects):
        partners = dict(zip(people, assignment))
        partners.update(zip(assignment, people))
        preferred = {x: ranking[:ranking.index(partners[x])] for x, ranking in rankings.items()}
        if any(person in preferred[project] for person in people for project in preferred[person]):
            continue
        ranks = [len(preferred[x]) + 1 for x in people + projects]
        stable[''.join(assignment)] = (max(ranks), sum(ranks)), ranks
    best = min(score for score, _ in stable.values())
    tied = sorted(plan for plan, (score, _) in stable.items() if score == best)
    plan = tied[0]
    ranks = stable[plan][1]
    return (dict(plan=plan, worst=best[0]),
            dict(stable=len(stable), tied=tied, plan=plan, student_ranks=ranks[:6], project_ranks=ranks[6:]))


class ToolReferences(unittest.TestCase):
    def test_reference_calculations(self):
        solvers = {'T61': refund, 'T62': warehouses, 'T63': recycling, 'T64': alignment,
                   'T65': procurement, 'T66': matching}
        self.assertCountEqual([task['id'] for task in TOOLS], solvers.keys())
        for task in TOOLS:
            with self.subTest(case=task['id']):
                values, final = solvers[task['id']](task['docs'])
                self.assertEqual(values, task['values'])
                final['new_rev'] = task['docs'][task['book']]['rev'] + 1
                self.assertEqual(final, task['final'])
                self.assertEqual(list(task['final'])[-1], 'new_rev')

    def test_discovery_and_commit(self):
        for task in TOOLS:
            with self.subTest(case=task['id']):
                session = CaseSession(task)
                trace = actions(task)
                self.assertLessEqual(len(trace), TOOL_TURNS)
                for action in trace:
                    reply = session.apply(json.dumps(action))
                    self.assertNotIn('error', reply)
                self.assertEqual(session.seen, set(task['needed']))
                self.assertTrue(all(c['ok'] for c in session.checks()), session.checks())
