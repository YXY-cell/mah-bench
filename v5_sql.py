"""Parameterized tasks. Python enumerates the small instances independently of SQLite."""
import itertools
import random


SPECS = {
    'X51': ('带权网络的全部最小顶点割',
            'vertices(id INT,cost INT) 的 id 连续为 0..n-1，2<=n<=9。arcs(a INT,b INT) 是有向边，可含环、重边、自环。'
            '源点 0、汇点 n-1 不可删除，其他顶点代价为非负整数。删除集合使源点无法到达汇点时称为割。'
            '按总代价、再按删除点数，两级最小化。输出一行 (最优代价,最小点数,并列最优集合个数,所有最优集合交集的位掩码)。'
            '掩码第 id 位对应顶点 id。原先不连通时空集也是割，无可行割时返回零行。'),
    'X52': ('双寄存器事务的可串行化证书',
            'ops(id INT,r INT,need INT,w INT,val INT) 有 1..7 行，id 连续从 0 起。两寄存器 0、1 初值均为 0。'
            'before_op(a INT,b INT) 每行要求 a 严格早于 b，可有重复或矛盾。每个事务恰执行一次，执行时寄存器 r 必须等于 need，'
            '随后将寄存器 w 改为 val。仅统计可以执行完全部事务的 ID 排列。按 id 输出每个事务的 '
            '(id,完整排列总数,最早位置,最晚位置,可能位置掩码)，位置从 1 开始，位置 p 的位权是 2^(p-1)。'
            '无解时每个 id 仍输出一行，后三项依次为 NULL、NULL、0。'),
}
DDL = {'vertices': 'id INTEGER,cost INTEGER', 'arcs': 'a INTEGER,b INTEGER',
       'ops': 'id INTEGER,r INTEGER,need INTEGER,w INTEGER,val INTEGER', 'before_op': 'a INTEGER,b INTEGER'}


def cut_fixture(seed):
    rng = random.Random(seed)
    size = rng.randrange(4, 10)
    vertices = [(i, rng.randrange(4)) for i in range(size)]
    edges = [(i, i+1) for i in range(size-1)]
    edges += [(rng.randrange(size), rng.randrange(size)) for _ in range(size)]
    if seed % 6 == 0:
        edges = [(0, 1), (1, 0)]
    elif seed % 6 == 1:
        edges.append((0, size-1))
    elif seed % 6 == 2:
        vertices = [(i, 1) for i in range(size)]
        edges = [(i, i+1) for i in range(size-1)]
    best, masks = None, []
    for bits in range(1 << (size-2)):
        removed = bits << 1
        seen, pending = {0}, [0]
        while pending:
            node = pending.pop()
            for src, dst in edges:
                if src == node and dst not in seen and not removed & (1 << dst):
                    seen.add(dst)
                    pending.append(dst)
        if size-1 in seen:
            continue
        key = (sum(cost for i, cost in vertices if removed & (1 << i)), bits.bit_count())
        if best is None or key < best:
            best, masks = key, []
        if key == best:
            masks.append(removed)
    rows = []
    if masks:
        common = masks[0]
        for mask in masks:
            common &= mask
        rows.append((*best, len(masks), common))
    return {'vertices': vertices, 'arcs': edges}, rows


def serial_fixture(seed):
    rng = random.Random(seed)
    size = 5 + seed % 3
    order = rng.sample(range(size), size)
    state, ops = [0, 0], []
    for ident in order:
        read, write, value = rng.randrange(2), rng.randrange(2), rng.randrange(3)
        ops.append((ident, read, state[read], write, value))
        state[write] = value
    before = [(a, b) for a, b in itertools.combinations(order, 2) if rng.randrange(7) == 0]
    if seed % 6 == 0:
        before.extend([(order[0], order[1]), (order[1], order[0])])
    elif seed % 6 == 1:
        ops = [(i, 0, 0, 1, i) for i in range(size)]
        before = [(0, size-1), (0, size-1)]
    count, positions = 0, [set() for _ in ops]
    for path in itertools.permutations(ops):
        ids = [op[0] for op in path]
        if any(ids.index(a) >= ids.index(b) for a, b in before):
            continue
        registers = [0, 0]
        for _, read, need, write, value in path:
            if registers[read] != need:
                break
            registers[write] = value
        else:
            count += 1
            for pos, i in enumerate(ids, 1):
                positions[i].add(pos)
    rows = [(i, count, min(p, default=None), max(p, default=None), sum(1 << (v-1) for v in p))
            for i, p in enumerate(positions)]
    return {'ops': ops, 'before_op': before}, rows


FIXTURES = {'X51': cut_fixture, 'X52': serial_fixture}
