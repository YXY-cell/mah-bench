"""Deterministic MAH v4 tasks. Submitted pagination plans are data, never code."""
import json
import re


def _task(code, group, title, prompt, **expected):
    return dict(id=code, group=group, title=title, prompt=prompt +
                '\n提交一个 JSON 对象，可用 JSON 代码块包裹。', expected=expected)


TASKS = [
    _task('E41', 'backend', '实现可恢复的快照分页',
          '为 GET /events 实现一个可执行的 JSON 查询计划。事件有 tenant（字符串）、seq（提交序号）、'
          'time（整数事件时间）、id（全局唯一整数）。请求参数 owner、snap、limit（正整数）、cursor。只返回所属租户且 seq 不大于快照号的事件，'
          '按时间从新至旧，同时间按 id 升序。cursor 为空时从头开始，否则从其位置严格向后读，即使游标对应的记录已被归档。'
          '每次最多返回 limit 条，仅当还有符合条件的记录时才发下一游标，值为本页末行的排序键。'
          '提交 {"plan":{...}}，计划恰含四个字段。where 是 AND 子句数组，每项为 [事件字段,运算符,请求参数]，'
          '支持 tenant 对 owner、seq 对 snap 的 eq/lt/le/gt/ge 比较，可任意排列。order 是非空排序键数组，'
          '元素取 time+、time-、id+、id-（+ 升序，- 降序，同字段最多一次）。seek 取 after（排在游标后）、'
          'at_or_after 或 none，按所选 order 的字典序比较对应游标字段。next 取 overflow（有余项）、'
          'full（页满）或 never。执行器负责截取 limit 条及编码游标。例：时间相同的 id 3、7，limit=1 时应先返回 3 并可续读 7。',
          plan=dict(where=[['tenant', 'eq', 'owner'], ['seq', 'le', 'snap']],
                    order=['time-', 'id+'], seek='after', next='overflow')),
    _task('E42', 'backend', '支付重试的幂等契约',
          'POST /credit 以 (租户,key) 缓存成功响应五分钟，首次提交时刻 t 起在 t<=now<t+5 有效，重放不续期。'
          '先检查缓存，同金额重放原状态码和收据，不同金额返回 409。未命中时非正金额返回 422 且不缓存；'
          '其余原子入账并返回 201，全局收据从 1 连续编号。按序处理 (分钟,租户,key,金额)：'
          '(0,A,x,4),(1,A,x,4),(2,B,x,7),(3,A,x,6),(4,A,y,0),(4,A,y,3),(5,A,x,6),(6,B,x,7)。'
          '给每次调用的 status 和 receipt 两个数组（失败的收据为 null），再给最终 balance（按 A,B 顺序）。',
          status=[201, 201, 201, 409, 422, 201, 201, 201], receipt=[1, 1, 2, None, None, 3, 4, 2], balance=[13, 7]),
    _task('E43', 'backend', '条件写入与并发删除',
          '资源初值 value=8、rev=4。GET 返回 [value,rev]，含已删除的墓碑 [null,rev]。'
          'PATCH(expected,delta) 与 DELETE(expected) 均按提交顺序原子执行：先比较修订号，不同返回 412；'
          '相同但已删除返回 404；否则修改（PATCH 累加、DELETE 置空），rev 加一并返回 204。'
          'A、B 同时 GET 保存各自快照，依次提交 B.PATCH(B快照.rev,+2)、A.DELETE(A快照.rev)。'
          '接着 A 重新 GET、C GET；再依次提交 A.DELETE(A新快照.rev)、C.PATCH(C快照.rev,+5)。'
          '最后 B GET 并提交 B.PATCH(B新快照.rev,+1)。给 writes（五次写的状态码）、reads（依次为 A新、C、B新三次 GET 的结果）、'
          'final（最终 [value,rev]）。',
          writes=[204, 412, 204, 412, 404], reads=[[10, 5], [10, 5], [None, 6]], final=[None, 6]),
    _task('P41', 'project', '跨模块的负缓存失效',
          '同一进程中，路由 R.read(k) 先问缓存 C，命中则直接返回；未命中才读 DB 并缓存结果至 t+4，含 null，'
          '有效条件 t<expiry。写入 W.put(k,v) 先提交 DB 再调用 C.drop("obj:"+k)。C.get/set 实际都用 "row:"+k。'
          'DB 从空开始。日志为 0 read(a), 1 put(a,7), 2 read(a), 4 read(a), 5 put(a,9), 6 read(a), 8 read(a)。'
          '提交 actual（按时间顺序列五次 read 的值）、db_reads（实际回源的时刻）。'
          '只允许改一处，从 drop_prefix、get_prefix、expiry_comparison 三者中选择能统一失效与读写缓存键的修复 fix，'
          '并提交修复后从空状态重放的 corrected（五次读值）。',
          actual=[None, None, 7, 7, 9], db_reads=[0, 4, 8], fix='drop_prefix', corrected=[None, 7, 7, 9, 9]),
    _task('R41', 'research', '分层后反转的干预效果',
          '观察性数据为 [成功数,人数]。轻症：新疗法 [18,20]，常规 [72,90]；重症：新疗法 [32,80]，常规 [2,10]。'
          '目标人群轻症占 2/5、重症占 3/5。均按“新减常规”方向，以百分点作单位给整数：crude（合并原始人数的差），'
          'strata（依次为轻、重的层内差），standardized（按目标构成标化的差）。观察到的新疗法分配与基线严重程度相关。'
          '若其余因果识别条件成立，还需控制哪项基线变量？adjust 从 severity、post_treatment_response、none 中选。',
          crude=-24, strata=[10, 20], standardized=16, adjust='severity'),
    _task('G41', 'grounding', '勘误与撤回后的证据链',
          '仅依据以下材料回答截至 5 月 8 日的闸门 K 状态。S1 主管签发：5 月 6 日 08:00 开放。'
          'S2 主管签发：替换 S1 的开放时刻为 09:30，不涉及其余字段。S3 记者：目击 09:10 已开门。'
          'S4 主管签发：撤回 S2，明确恢复 S1。S5 主管草案：拟改到 10:00。'
          '签发文件仅证明核准计划，并不证明实际执行；记者自述仅为单一线索，实际时刻须两份独立实测吻合才能确定。'
          '交 approved（核准的 HH:MM）、actual（可确定的实际开放时刻，否则 null）、chain（依生效顺序列出从初版到现行计划的全部签发编号），'
          'observation（唯一直接声称观察现场的编号）。', approved='08:00', actual=None, chain=['S1', 'S2', 'S4'], observation='S3'),
    _task('I41', 'instruction', '按受众与撤单规则生成交接单',
          '处理跨班留言：“Hold all parcels marked glass. Release the rest unless a later note cancels release.” '
          '登记按先后：B4 glass 李岚，A2 paper 周宁，C7 wool 王林，D1 metal 许青。稍后备注仅取消 A2 放行。'
          '柜台 internal 按号升序列所有暂扣件，格式“号/姓”（姓名首字）。门口 public 仅列可领取件，'
          '按登记先后用代号最后一位，以全角顿号连接并套入固定模板“可领取：…。”。released 给放行件数。',
          internal=['A2/周', 'B4/李'], public='可领取：7、1。', released=2),
    _task('Q41', 'reasoning', '带一次免费换乘的路径计数',
          '有向边与票价：S→A 2，S→B 2，A→B 1，A→T 5，B→C 4，B→T 6，C→T 2。'
          '从 S 到 T 必须在恰好一条边上使用免票券（该边费用为零），不可重复经过车站。'
          '求 min_cost、ways（最优的“路线+免票边”组合数）以及 plans（所有最优组合，编码为“站点串/免费边起终点串”，按字典序升序）。',
          min_cost=2, ways=2, plans=['SAT/AT', 'SBT/BT']),
    _task('A41', 'adaptation', '换班后迁移计数器规则',
          '旧计数器从状态 s=0 开始。读 x 更新为 (s+a) mod 5，读 y 更新为 (b*s+c) mod 5。'
          'a,b,c 均在 0..4，每次输出更新后的 s。旧样张从头读 xyxy 输出 2,0,2,0；再从头读 y 输出 1。'
          '新版交接规则仅交换输入标签 x、y，并在每次更新后对外显示 (s+2) mod 5，内部状态不受显示影响。'
          '提交 coeff=[a,b,c]，old、new 为分别从零处理 yyxxy 的五个对外输出。',
          coeff=[2, 2, 1], old=[1, 3, 0, 2, 0], new=[4, 1, 1, 1, 3]),
]


# Each case is (events, owner, snap, limit, cursor, expected IDs, next cursor).
# Events deliberately arrive out of sort order. Cursors are (time, id).
_PAGE_CASES = (
    ('租户隔离与快照边界', [('a', 8, 5, 4), ('0', 1, 9, 9), ('b', 2, 8, 3), ('a', 6, 1, 8), ('a', 7, 7, 1)],
     'a', 7, 4, None, [1, 8], None),
    ('同刻稳定排序与溢出', [('b', 4, 2, 9), ('b', 2, 9, 7), ('b', 1, 9, 2), ('b', 3, 9, 5)],
     'b', 4, 2, None, [2, 5], (9, 5)),
    ('严格续读与刚好满页', [('b', 2, 9, 7), ('b', 1, 9, 2), ('b', 3, 7, 6)],
     'b', 4, 2, (9, 2), [7, 6], None),
    ('游标行归档后的续读', [('z', 2, 9, 2), ('z', 1, 9, 6), ('z', 3, 8, 1)],
     'z', 7, 1, (9, 4), [6], (9, 6)),
    ('快照无可见记录', [('a', 8, 3, 1), ('c', 1, 4, 2)], 'a', 2, 1, None, [], None),
)
_COMPARISONS = {'eq': lambda a, b: a == b, 'lt': lambda a, b: a < b,
                'le': lambda a, b: a <= b, 'gt': lambda a, b: a > b, 'ge': lambda a, b: a >= b}


def _valid_plan(p):
    if not isinstance(p, dict) or set(p) != {'where', 'order', 'seek', 'next'}:
        return False
    if not isinstance(p['where'], list):
        return False
    for clause in p['where']:
        if not isinstance(clause, list) or len(clause) != 3 or not all(isinstance(s, str) for s in clause):
            return False
        left, op, right = clause
        if (left, right) not in {('tenant', 'owner'), ('seq', 'snap')} or op not in _COMPARISONS:
            return False
    order = p['order']
    return (isinstance(order, list) and 1 <= len(order) <= 2
            and all(term in ('time+', 'time-', 'id+', 'id-') for term in order)
            and len({term[:-1] for term in order}) == len(order)
            and p['seek'] in ('after', 'at_or_after', 'none') and p['next'] in ('overflow', 'full', 'never'))


def _page(plan, events, owner, snap, limit, cursor):
    def key(row):
        return tuple(row[term[:-1]] * (1 if term[-1] == '+' else -1) for term in plan['order'])

    params = {'owner': owner, 'snap': snap}
    boundary = key(dict(zip(('time', 'id'), cursor))) if cursor is not None else None
    matches = []
    for event in events:
        row = dict(zip(('tenant', 'seq', 'time', 'id'), event))
        if not all(_COMPARISONS[op](row[left], params[right]) for left, op, right in plan['where']):
            continue
        if boundary is not None and plan['seek'] != 'none':
            if key(row) < boundary or (key(row) == boundary and plan['seek'] == 'after'):
                continue
        matches.append(row)
    matches.sort(key=key)
    page = matches[:limit]
    has_next = (plan['next'] == 'overflow' and len(matches) > limit or
                plan['next'] == 'full' and len(page) == limit)
    token = tuple(page[-1][term[:-1]] for term in plan['order']) if has_next else None
    return [row['id'] for row in page], token


def _check(label, ok, detail):
    return dict(label=label, ok=ok, detail=detail)


def _show(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def grade_v4(task, text):
    """Score a JSON (optionally fenced) response, preserving stable diagnostic labels."""
    obj = {}
    if isinstance(text, str) and len(text) <= 64000:
        raw = text.strip()
        fence = re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```', raw, re.S | re.I)
        try:
            parsed = json.loads(fence[1] if fence else raw)
            if isinstance(parsed, dict):
                obj = parsed
        except (ValueError, RecursionError):
            pass
    if task['id'] == 'E41':
        plan = obj.get('plan')
        valid = _valid_plan(plan)
        checks = []
        for label, events, owner, snap, limit, cursor, ids, next_cursor in _PAGE_CASES:
            if not valid:
                checks.append(_check(label, False, '缺少可执行计划，或计划字段不符合语法'))
                continue
            actual = _page(plan, events, owner, snap, limit, cursor)
            ok = actual == (ids, next_cursor)
            checks.append(_check(label, ok, '通过' if ok else f'应返回页/游标 {_show([ids,next_cursor])}，实际 {_show(actual)}'))
        return checks
    checks = []
    for field, expected in task['expected'].items():
        if field not in obj:
            checks.append(_check(field, False, '缺少字段 ' + field))
        else:
            actual = obj[field]
            # All fixed answer fields use integers, strings, null or ordered arrays thereof.
            submitted = _show(actual)
            ok = submitted == _show(expected)
            checks.append(_check(field, ok, '通过' if ok else f'预期 {_show(expected)}，实际 {submitted[:150]}'))
    return checks
