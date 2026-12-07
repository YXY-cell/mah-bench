"""Verify a submitted decision tree on every reachable single-error transcript."""
from functools import lru_cache


MASKS = (170, 204, 240, 102, 90, 60, 150)
COSTS = (1, 2, 2, 1, 3, 2, 3)
PROMPT = (
    '隐藏编号 h 属于 0..7。查询 j=0..6 的掩码依次为 [170,204,240,102,90,60,150]，'
    '代价依次为 [1,2,2,1,3,2,3]。真实答复是掩码第 h 位，最低位为第 0 位。整条路径上对手最多翻转一次答复。'
    '查询可重复，后续查询可依赖已见答复。设计在所有允许情形下都能识别 h 的决策树，最小化最坏路径总代价。'
    '提交 JSON 对象，budget 为最优最坏代价，tree 为嵌套树。叶子是猜测的整数 h，内部节点为 [j,收到0后的子树,收到1后的子树]。'
    '树深最多 24 次查询，永远不可达的分支可填任意合法叶子。接受任意最优树。'
)


def reference():
    """Solve bounded minimax over candidates with zero/one previous lies."""
    @lru_cache(None)
    def choose(clean, used, remaining):
        possible = clean | used
        if possible.bit_count() <= 1:
            return max(0, possible.bit_length()-1)
        for query, (mask, cost) in enumerate(zip(MASKS, COSTS)):
            if remaining < cost:
                continue
            children = []
            for truth in (~mask, mask):
                child = choose(clean & truth, (used & truth) | (clean & ~truth), remaining-cost)
                if child is None:
                    break
                children.append(child)
            if len(children) == 2:
                return [query, *children]
        return None

    # Asking each of the first three bit queries three times always succeeds.
    for budget in range(3 * sum(COSTS[:3]) + 1):
        tree = choose(255, 0, budget)
        if tree is not None:
            return dict(budget=budget, tree=tree)
    raise AssertionError('three majority votes give a feasible policy')


ANSWER = reference()


def grade_policy(obj):
    tree = obj.get('tree')
    # Track the actual hidden ID and the flip explicitly, independently of the solver.
    def walk(node, hidden, lied, spent, depth):
        if type(node) is int:
            return spent if node == hidden else None
        if not isinstance(node, list) or len(node) != 3 or depth >= 24:
            return None
        query = node[0]
        if type(query) is not int or not 0 <= query < len(MASKS):
            return None
        bit = MASKS[query] >> hidden & 1
        total = spent + COSTS[query]
        paths = [walk(node[1+bit], hidden, lied, total, depth+1)]
        if not lied:
            paths.append(walk(node[2-bit], hidden, True, total, depth+1))
        return None if None in paths else max(paths)

    def valid(node, depth=0):
        if type(node) is int:
            return 0 <= node < 8
        return (isinstance(node, list) and len(node) == 3 and depth < 24 and
                type(node[0]) is int and 0 <= node[0] < len(MASKS) and
                valid(node[1], depth+1) and valid(node[2], depth+1))

    totals = [walk(tree, hidden, False, 0, 0) for hidden in range(8)] if valid(tree) else [None]*8
    claimed = obj.get('budget')
    best = ANSWER['budget']
    checks = [('最优代价', type(claimed) is int and claimed == best, f'最优最坏代价 {best}')]
    for lo in (0, 4):
        ok = all(v is not None for v in totals[lo:lo+4])
        checks.append((f'编号 {lo}–{lo+3} 的全部答复', ok, '枚举零次及任一位置一次翻转'))
    reached = all(v is not None for v in totals) and max(totals) == best
    checks.append(('策略达到下界', reached, f'正确树的最坏路径代价应为 {best}'))
    return [dict(label=label, ok=ok, detail=detail) for label, ok, detail in checks]
