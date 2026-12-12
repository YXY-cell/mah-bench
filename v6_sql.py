"""Small deterministic database instances with independent Python reference algorithms."""
from collections import deque
from itertools import combinations, product
from random import Random


SPECS = {
    'X61': ('派工最优解的逐人可选范围',
            'staff(id INT) 为 1..5 人，id 从 0 连续编号。offers(person INT,job INT,cost INT) 是可选匹配，'
            'job 在 0..4，cost 为 -9..9 的整数，同一人和工作可有多条报价。每人、每工作最多匹配一次，'
            '可以空缺。先最大化匹配数，再最小化总成本。相同的人岗分配只计一次，按最低报价结算。'
            '按人员 id 升序，每人输出 (id,全局最大匹配数,全局最小成本,并列最优分配总数,此人的可能去向掩码)。'
            '遍历全部最优解，能分到 j 就置位 2^j，能空缺就置位 32。无报价时空方案也计一次。'),
    'X62': ('缺货不回补的库存批次追溯',
            'stock(seq INT,item TEXT,delta INT)，seq 正整数且全表唯一，按 seq 升序处理，各商品初始库存为零。'
            '正数表示独立入库批次，负数表示请求出库，零忽略。每次按先进先出依次扣批次，缺货部分立即作废，'
            '不从后续入库扣减。按入库 seq 升序逐批输出 (入库seq,实际出库量,剩余量,最后一次从本批出库的seq)，'
            '从未使用的末列为 NULL。最多 80 条，单次绝对量可达十亿。'),
    'X63': ('最短可区分输入与等价状态',
            'machine(id INT,z INT,o INT,accept INT)，共 n=2..6 个状态，id 连续为 0..n-1，'
            'z、o 分别是输入 0、1 的目标状态 id，accept 取 0 或 1。两状态读完同一二进制串后 accept 不同则被区分，'
            '允许空串。对每对 i<j 按 i,j 升序输出 (i,j,最短区分串长度,该长度的区分串个数,其中字典序最小的串)。'
            '串为文本，保留前导零，空串为零长度文本。等价时后三列为 NULL,0,NULL。可用最短长度至多 n-2 的性质。'),
    'X64': ('循环依赖的合并与传播范围',
            'modules(id INT,weight INT) 有 1..12 个模块，id 唯一，weight 可为负。deps(src INT,dst INT) '
            '表示 src 变化直接触发 dst，端点均存在，可有重边或自环。互相可达的模块合并为一组，组号为组内最小 id。'
            '按组号升序每组输出 (组号,组内模块数,直接触发本组的不同外部组数,变化从本组可传播到的不同模块的权重之和)。'
            '传播含起始组，任意步可达即计，多个模块即使权重相同也分别计入。'),
}

DDL = {
    'staff': 'id INTEGER',
    'offers': 'person INTEGER,job INTEGER,cost INTEGER',
    'stock': 'seq INTEGER,item TEXT,delta INTEGER',
    'machine': 'id INTEGER,z INTEGER,o INTEGER,accept INTEGER',
    'modules': 'id INTEGER,weight INTEGER',
    'deps': 'src INTEGER,dst INTEGER',
}


def assignments(seed):
    rng = Random(seed + 6100)
    size = 1 + seed % 5
    offers = [(i, j, rng.randint(-4, 4)) for i in range(size) for j in range(5) if rng.random() < .48]
    if seed % 8 == 0:
        offers = []
    elif seed % 8 == 1:
        offers = [(i, j, 0) for i in range(size) for j in range(2)]
    if offers:
        i, j, cost = rng.choice(offers)
        offers.extend([(i, j, cost), (i, j, cost + 3)])
    rng.shuffle(offers)
    choices = [{5: 0} for _ in range(size)]  # 5 denotes no assignment
    for i, j, cost in offers:
        choices[i][j] = min(cost, choices[i].get(j, cost))
    feasible = []
    for plan in product(*choices):
        jobs = [j for j in plan if j != 5]
        if len(set(jobs)) == len(jobs):
            charge = sum(options[j] for options, j in zip(choices, plan))
            feasible.append(((-len(jobs), charge), plan))
    best = min(key for key, _ in feasible)
    winners = [plan for key, plan in feasible if key == best]
    rows = [(i, -best[0], best[1], len(winners), sum(1 << j for j in {p[i] for p in winners}))
            for i in range(size)]
    return {'staff': [(i,) for i in range(size)], 'offers': offers}, rows


def stock(seed):
    rng = Random(seed + 6200)
    movements = [('a', -8), ('a', 5), ('a', 3), ('a', -6), ('a', -3), ('a', 4), ('b', 0)]
    movements.extend((rng.choice('abc'), rng.randint(-9, 8)) for _ in range(40))
    if seed == 0:
        movements = [('z', -8), ('b', 0)]
    elif seed % 5 == 1:
        movements += [('x', 10**9)] * 4 + [('x', -10**9)] * 3
    rows, queues, batches = [], {}, []
    for seq, (item, delta) in enumerate(movements, 1):
        rows.append((seq * 3, item, delta))
        pending = queues.setdefault(item, deque())
        if delta > 0:
            batches.append([seq * 3, 0, delta, None])
            pending.append(batches[-1])
        while delta < 0 and pending:
            batch = pending[0]
            take = min(-delta, batch[2])
            batch[1] += take
            batch[2] -= take
            batch[3] = seq * 3
            delta += take
            if batch[2] == 0:
                pending.popleft()
    rng.shuffle(rows)
    return {'stock': rows}, list(map(tuple, batches))


def distinguish(seed):
    rng = Random(seed + 6300)
    n = 2 + seed % 5
    machine = [(i, rng.randrange(n), rng.randrange(n), rng.randrange(2)) for i in range(n)]
    if seed % 6 == 0:
        machine = [(i, o, z, 0) for i, z, o, _ in machine]
    elif seed % 6 == 1:
        machine = [(i, min(i+1, n-1), min(i+1, n-1), int(i == n-1)) for i in range(n)]
    # Partition by signatures, refining until no pair of states splits.
    pairs = list(combinations(range(n), 2))
    found = {(i, j): (0, 1, '') for i, j in pairs if machine[i][3] != machine[j][3]}
    while True:
        new = {}
        for i, j in pairs:
            if (i, j) in found:
                continue
            options = []
            for col in (1, 2):
                suffix = found.get(tuple(sorted((machine[i][col], machine[j][col]))))
                if suffix:
                    length, count, word = suffix
                    options.append((length+1, count, str(col-1)+word))
            if options:
                new[i, j] = (options[0][0], sum(c for _, c, _ in options), min(w for _, _, w in options))
        if not new:
            break
        found.update(new)
    rng.shuffle(machine)
    return {'machine': machine}, [(i, j, *found.get((i, j), (None, 0, None))) for i, j in pairs]


def propagation(seed):
    rng = Random(seed + 6400)
    ids = sorted(rng.sample(range(1, 100), 1 + seed % 12))
    weights = {i: rng.randint(-3, 5) for i in ids}
    edges = [(rng.choice(ids), rng.choice(ids)) for _ in range(2 * len(ids))]
    if seed % 7 == 0:
        edges = []
    elif len(ids) >= 4:
        a, b, c, d = ids[:4]
        edges += [(a, b), (b, a), (a, c), (b, c), (c, d), (c, d)]
    reach = {i: {i} for i in ids}
    for a, b in edges:
        reach[a].add(b)
    for k in ids:
        for i in ids:
            if k in reach[i]:
                reach[i].update(reach[k])
    group = {i: min(j for j in reach[i] if i in reach[j]) for i in ids}
    rows = []
    for rep in sorted(set(group.values())):
        incoming = {group[a] for a, b in edges if group[b] == rep and group[a] != rep}
        rows.append((rep, list(group.values()).count(rep), len(incoming), sum(weights[j] for j in reach[rep])))
    return {'modules': list(weights.items()), 'deps': edges}, rows


FIXTURES = {'X61': assignments, 'X62': stock, 'X63': distinguish, 'X64': propagation}
