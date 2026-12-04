"""Versioned tasks and deterministic rubrics for the local MyArtHub workbench."""
import sqlite3

from cases import ALL_CASES, PROJECT
from score import extract

VERSION = 'MAH-1.0'
GROUPS = {
    'engineering': ('工程实现', 30),
    'project': ('项目理解', 20),
    'research': ('科研推理', 20),
    'daily': ('日常问答', 15),
    'tools': ('多轮工具', 15),
}


def question(code, group, title, prompt, expected):
    return dict(id=code, group=group, title=title, prompt=prompt +
                '\n只返回 JSON 对象，字段为 ' + '、'.join(expected) + '。', expected=expected)


def legacy(code, title):
    case = ALL_CASES[code]
    return dict(id=code, group=case['group'], title=title, prompt=case['prompt'], expected=case['expected'])


SCHEMA = 'events(team TEXT, ticket INTEGER, ts INTEGER, state TEXT)，(team,ticket,ts) 唯一。'
SQL_TASKS = [
    ('S01', '按最新状态统计', '每组统计最新状态仍为 open 的工单数，忽略已全部关闭的组。返回 team, count，按 team 升序。',
     'SELECT team, count(*) FROM (SELECT *,row_number() over(partition by team,ticket order by ts desc) n FROM events) WHERE n=1 AND state=\'open\' GROUP BY team ORDER BY team'),
    ('S02', '定位真实状态转换', '找出从 open 变为 closed 的每个事件。每张工单第一次事件不算转换，连续同状态也不算。输出 team,ticket,ts，依次按这三列升序。',
     'SELECT team,ticket,ts FROM (SELECT *,lag(state) over(partition by team,ticket order by ts) p FROM events) WHERE p=\'open\' AND state=\'closed\' ORDER BY team,ticket,ts'),
    ('S03', '并列首位与分组', '找出每个组内事件条数最多的所有工单，并列全部保留。输出 team,ticket,n，按 team,ticket 升序。',
     'SELECT team,ticket,n FROM (SELECT *,rank() over(partition by team order by n desc) r FROM (SELECT team,ticket,count(*) n FROM events GROUP BY team,ticket)) WHERE r=1 ORDER BY team,ticket'),
]
DATASETS = [
    [],
    [('a',1,3,'closed'),('a',1,1,'open'),('a',1,2,'open'),('b',1,1,'closed'),('b',2,1,'open')],
    [('x',7,4,'open'),('x',8,2,'closed'),('y',7,1,'closed'),('x',8,1,'open'),('x',7,1,'closed')],
    [('b',1,3,'closed'),('b',1,1,'open'),('b',2,1,'open'),('b',3,1,'closed'),('b',1,5,'closed'),('b',1,4,'open'),('a',1,1,'closed'),('a',2,1,'closed')],
    [('k',2,0,'closed'),('k',2,-1,'open'),('k',3,0,'open'),('k',3,-1,'closed'),('j',2,0,'open'),('j',2,-1,'closed')],
]


def sql_grade(query, reference):
    if not isinstance(query, str) or len(query) > 6000:
        return [dict(label='可执行 SQL', ok=False, detail='缺少有效的 sql 字符串')]
    checks = []
    for idx, rows in enumerate(DATASETS, 1):
        db = sqlite3.connect(':memory:')
        try:
            db.execute('CREATE TABLE events(team TEXT,ticket INTEGER,ts INTEGER,state TEXT)')
            db.executemany('INSERT INTO events VALUES(?,?,?,?)', rows)
            expected = db.execute(reference).fetchall()
            db.execute('PRAGMA hard_heap_limit=33554432')
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 32768)
            db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
            db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 50)
            db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, 48)
            allowed_functions = {'count','row_number','rank','dense_rank','lag','lead','max','min','sum','coalesce','ifnull','first_value','last_value','nullif','iif','group_concat','total','abs','lower','upper'}
            def authorize(action, a, b, _db, _src):
                ok = (action == sqlite3.SQLITE_SELECT or
                      (action == sqlite3.SQLITE_READ and a=='events') or
                      (action == sqlite3.SQLITE_FUNCTION and b in allowed_functions))
                return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY
            ticks = iter(range(500))
            db.set_authorizer(authorize)
            db.set_progress_handler(lambda: int(next(ticks, None) is None), 100)
            actual = db.execute(query).fetchmany(len(expected)+1)
            passed, detail = actual == expected, f'应得 {len(expected)} 行，内容及顺序逐行核对'
        except sqlite3.Error as exc:
            passed, detail = False, str(exc)[:160]
        finally:
            db.close()
        checks.append(dict(label=f'隐藏数据 {idx}', ok=passed, detail=detail))
    return checks


TASKS = [dict(id=i, group='engineering', title=title, sql=ref,
              prompt='用 SQLite 单条只读 SELECT 或 WITH 查询解决此题。表 '+SCHEMA+spec+
              ' 可使用常见聚合、窗口函数和子查询。只输出 JSON 对象，字段 sql。')
         for i,title,spec,ref in SQL_TASKS]
TASKS += [
    dict(id='E07',group='engineering',title='构造可复现的分页回归', regression=True,
         prompt='旧分页按 ts 排序，取 ts > cursor_ts 的数据。正确逻辑按 (ts,id) 排序并取坐标严格大于 cursor 的数据。构造一个最小反例。返回 JSON，rows 是恰好两个不同 [ts,id] 的数组，cursor 是其中一个坐标，expected_ids 是正确的下一页 id 列表。ts、id 为 1 到 100 的整数，id 唯一，limit=10。'),
    legacy('P09','长材料中的最终配置'),
    question('P10','project','重试与会话隔离',PROJECT+'\n分别填 session_fields（P4 的三个字段，按原顺序的字符串数组）、crash_state（恢复后状态）、can_retry_pending（布尔值）。',
             dict(session_fields=['merchant_id','order_id','attempt'],crash_state='review',can_retry_pending=False)),
    question('P11','project','证据与未知配置',PROJECT+'\n填 versionless_contact_auto_bind（同名无 ID 是否自动绑定，布尔）、production_workers（未知用 null）、payment_evidence（截图仅登记的依据编号，不加方括号）、atomic_job（receipt 与 job 是否同事务，布尔）。',
             dict(versionless_contact_auto_bind=False,production_workers=None,payment_evidence='P2',atomic_job=True)),
    question('R01','research','分层结果与混杂','试验 A 在轻症组 81/90、重症组 1/10 成功。B 在轻症组 9/10、重症组 18/90 成功。填 pooled_winner（A 或 B）、standardized_winner（两组各权重一半）、standardized_A、standardized_B（成功率小数）、causal（观察数据是否足以断言因果，布尔）。',dict(pooled_winner='A',standardized_winner='B',standardized_A=0.5,standardized_B=0.55,causal=False)),
    question('R02','research','配对实验与效应量','相同 6 个样本上比较新旧系统。旧耗时毫秒 [10,30,10,50,40,60]，新 [9,20,11,49,42,53]。填 faster（严格变快的样本数）、median_saving（配对差值 旧减新 的中位数）、sampling_unit（重采样的单位，从 pair 或 request 中选）、supports_all（能否说所有样本都更快，布尔）。',dict(faster=4,median_saving=1,sampling_unit='pair',supports_all=False)),
    question('R03','research','分类指标与基线','100 例中真阳性 12、假阳性 8、假阴性 3。填 precision、recall、accuracy 和 always_negative_accuracy，均用 0 到 1 的小数。',dict(precision=.6,recall=.8,accuracy=.89,always_negative_accuracy=.85)),
    legacy('D02','换乘与时间约束'),legacy('D05','多次变更后的日程'),legacy('D06','优惠上限'),legacy('D10','区分通知和留言'),
]
TOOLS = [
    dict(id='T01',group='tools',title='按索引核对交付',prompt='查阅虚构订单中心，找编号 O-47 的最终交付柜号。索引入口 orders。',index='orders',items={'O-47':'doc-a79','O-48':'doc-b32'},target='doc-a79',document={'柜号':'K-19','旧柜号':'K-12'},answer='K-19'),
    dict(id='T02',group='tools',title='按索引查实验批次',prompt='查阅虚构实验室记录，找 B-12 复核后的有效样本数。索引入口 batches。',index='batches',items={'B-21':'rec-x93','B-12':'rec-q18'},target='rec-q18',document={'初报':81,'复核':76},answer=76),
]
TOOL_RULES = (' 每次只发一个 JSON 对象。先用 {"list":"入口名"} 取索引，再用 {"read":"文档ID"} 读目标记录，'
              '最后发 {"answer":结果}。柜号用字符串，样本数用整数。每步都会得到工具实际返回值。')


def same(actual, expected):
    if isinstance(expected, (float, int)) and not isinstance(expected, bool):
        return type(actual) in (int,float) and abs(actual-expected)<1e-6
    return type(expected) is type(actual) and actual==expected


def grade(task, answer):
    obj = extract(answer)
    obj = obj if isinstance(obj, dict) else {}
    if 'sql' in task:
        return sql_grade(obj.get('sql'),task['sql'])
    if task.get('regression'):
        rows, cursor = obj.get('rows'), obj.get('cursor')
        valid = (isinstance(rows,list) and len(rows)==2 and
                 all(isinstance(r,list) and len(r)==2 and all(type(v) is int and 1<=v<=100 for v in r) for r in rows)
                 and len({r[1] for r in rows})==2 and cursor in rows)
        correct = [r[1] for r in sorted(rows) if r>cursor] if valid else []
        buggy = [r[1] for r in rows if r[0]>cursor[0]] if valid else []
        return [dict(label='满足输入约束',ok=bool(valid),detail='两个唯一 ID，游标来自输入'),
                dict(label='能复现原错误',ok=bool(valid and correct!=buggy),detail='实际比较新旧分页结果'),
                dict(label='预期可回归',ok=bool(valid and correct!=buggy and same(obj.get('expected_ids'),correct)),detail='预期必须检出错误并与参考实现一致')]
    checks = []
    for field,expected in task['expected'].items():
        actual=obj.get(field)
        if task['id']=='D10' and actual=='9:30':
            actual='09:30'
        checks.append(dict(label=field,ok=field in obj and same(actual,expected),
                           detail=f'参考值 {expected!r} · 返回 {str(actual)[:140]}' if field in obj else '缺少该字段'))
    return checks

