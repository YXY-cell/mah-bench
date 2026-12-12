"""Return a query, execute on held-out data and compare against independent Python oracles."""
from collections import defaultdict
import random
import sqlite3
from threading import Lock
from studio_challenge_advanced import EXTRA, payroll, sign_flips

from v5_sql import SPECS as V5_SPECS, DDL as V5_DDL, FIXTURES as V5_FIXTURES
from v6_sql import SPECS as V6_SPECS, DDL as V6_DDL, FIXTURES as V6_FIXTURES

DATASETS = 32
_SQL_LOCK = Lock()

SPECS = {
    'X01': ('双时态价格账本',
            'events(id INT, sku TEXT, effective INT, recorded INT, cents INT, voided INT); orders(id INT,sku TEXT,at INT,cut INT)。'
            '每单按 cut 时刻可见的版本计价。相同 sku、effective 先取 recorded<=cut 中 (recorded,id) 最大的修订；若修订 voided=1，该 effective 作废，恢复到更早的有效价格。选 effective<=at 最大的存活版本。输出每单 id、来源事件 id、cents，无价两个字段为 NULL，按订单 id 排序。'),
    'X02': ('重叠排班的分段结算',
            'slots(id INT,team TEXT,a INT,b INT,priority INT,rate INT); blocks(team TEXT,a INT,b INT)。每条区间均为半开整数区间，端点可达十亿。'
            '对每个 team，在任意区段取覆盖该段的最高 priority 排班，并列取最小 id。任意 block 覆盖期间免计时、免费。'
            '输出每个出现过排班的 team、可计费时间总长、总费用（时长乘胜出 rate）、连续工作段数。rate 为 0 仍计工作；相接的工作段即使换人也算一段，空档或免计时段使段数断开。按 team 排序。'),
    'X03': ('时刻表上的单次通行券',
            'legs(id INT,src TEXT,dst TEXT,dep INT,arr INT,fare INT)。从 A 的时刻 0 出发，终点 D，最多 4 段，允许中转回到同一站。'
            '首段 dep>=0；之后 dep 至少是上一段 arr+2，所有 arr>dep；最终 arr<=30。一张券可免去任意一段全价，也可不用。'
            '比较完整路径，依次最小化支付金额、到达时间、段数。输出唯一一行 (金额,到达时间,段数)，无可行路径则输出零行。'),
}
DDL = {
    'trans':'seq INTEGER,id INTEGER,op TEXT,src INTEGER,dst INTEGER,qty INTEGER,vs INTEGER,vd INTEGER,ref INTEGER',
    'pairs':'i INTEGER,x INTEGER,y INTEGER,z INTEGER',
    'events':'id INTEGER,sku TEXT,effective INTEGER,recorded INTEGER,cents INTEGER,voided INTEGER',
    'orders':'id INTEGER,sku TEXT,at INTEGER,cut INTEGER',
    'slots':'id INTEGER,team TEXT,a INTEGER,b INTEGER,priority INTEGER,rate INTEGER',
    'blocks':'team TEXT,a INTEGER,b INTEGER',
    'legs':'id INTEGER,src TEXT,dst TEXT,dep INTEGER,arr INTEGER,fare INTEGER',
}
SPECS.update(EXTRA)
SPECS.update(V5_SPECS)
SPECS.update(V6_SPECS)
DDL.update(V5_DDL)
DDL.update(V6_DDL)


def fixture(code, seed):
    if code in V6_FIXTURES:
        return V6_FIXTURES[code](seed)
    if code in V5_FIXTURES:
        return V5_FIXTURES[code](seed)
    if code=='X04':
        return payroll(seed)
    if code=='R24':
        return sign_flips(seed)
    rng=random.Random(seed)
    if code=='X01':
        ev=[(1,'a',1,1,30,0),(2,'a',3,2,24,0),(3,'a',3,2,0,1),(4,'a',3,5,7,0)]
        orders=[(1,'a',3,2),(2,'z',1,1),(3,'a',3,5)]
        for i in range(5,29):
            ev.append((i,rng.choice('abc'),rng.randrange(5),rng.randrange(6),rng.randrange(90),rng.randrange(2)))
        orders += [(i,rng.choice('abc'),rng.randrange(7),rng.randrange(8)) for i in range(4,24)]
        expected=[]
        for i,sku,at,cut in orders:
            visible={}
            for record in sorted(ev,key=lambda x:(x[3],x[0])):
                if record[1]==sku and record[2]<=at and record[3]<=cut:
                    visible[record[2]]=record
            winner=max((e for e in visible.values() if not e[5]),key=lambda e:e[2],default=None)
            expected.append((i,winner[0] if winner else None,winner[4] if winner else None))
        return {'events':ev,'orders':orders},expected
    if code=='X02':
        slots=[(1,'x',0,5,2,0),(2,'x',3,8,2,7),(3,'y',0,3,1,2),(4,'z',-10**9,10**9,2,3)]
        blocks=[('x',2,3),('y',-2,9),('z',1,100)]
        for i in range(5,21):
            a=rng.randrange(-3,10)
            slots.append((i,'x',a,a+rng.randint(1,8),rng.randrange(4),rng.randrange(9)))
        for _ in range(5):
            a=rng.randrange(12)
            blocks.append(('x',a,a+rng.randint(1,4)))
        expected=[]
        for team in sorted({s[1] for s in slots}):
            active=[s for s in slots if s[1]==team]
            off=[b for b in blocks if b[0]==team]
            times=sorted({v for s in active for v in s[2:4]}|{v for b in off for v in b[1:]})
            length=cost=segments=0
            prev=False
            for a,b in zip(times,times[1:]):
                winner=max((s for s in active if s[2]<=a<s[3]),key=lambda s:(s[4],-s[0]),default=None)
                on=winner is not None and not any(start<=a<end for _,start,end in off)
                if on:
                    length+=b-a
                    cost+=(b-a)*winner[5]
                    segments+=not prev
                prev=on
            expected.append((team,length,cost,segments))
        return {'slots':slots,'blocks':blocks},expected
    legs=[(1,'A','B',0,4,9),(2,'B','D',6,12,13),(3,'B','D',5,9,1)]
    if seed%4==0:
        legs=[]  # include unreachable destinations
    for i in range(4,38):
        src,dst=rng.sample('ABCD' if seed%4 else 'ABC',2)
        dep=rng.randrange(30)
        legs.append((i,src,dst,dep,dep+rng.randrange(1,8),rng.randrange(20)))
    paths=[]
    def visit(node,arrival,fares):
        if node=='D':
            paths.append((sum(fares)-max(fares),arrival,len(fares)))
        if len(fares)==4:
            return
        earliest=arrival+2 if fares else 0
        for _,src,dst,dep,arr,fare in legs:
            if src==node and dep>=earliest and arr<=30:
                visit(dst,arr,fares+[fare])
    visit('A',0,[])
    return {'legs':legs},[min(paths)] if paths else []


def judge_sql(code, query):
    if not isinstance(query,str) or not 0<len(query)<=16000:
        return [dict(label='提交可执行查询',ok=False,detail='需要 sql 字符串')]
    # hard_heap_limit is shared by all connections in this process. Never let
    # concurrently submitted solutions consume one another's grading budget.
    with _SQL_LOCK:
        return _evaluate(code, query)


def _evaluate(code, query):
    checks=[]
    for seed in range(DATASETS):
        tables,expected=fixture(code,seed)
        db=sqlite3.connect(':memory:')
        try:
            for name,rows in tables.items():
                db.execute(f'CREATE TABLE {name}({DDL[name]})')
                if rows:
                    params=','.join('?' for _ in rows[0])
                    db.executemany(f'INSERT INTO {name} VALUES({params})',rows)
            db.execute('pragma hard_heap_limit=33554432')
            db.execute("SELECT value FROM json_each('[0]')").fetchall()
            db.execute("SELECT value FROM json_tree('[0]')").fetchall()
            db.execute('pragma query_only=on')
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,32768)
            db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH,70)
            db.setlimit(sqlite3.SQLITE_LIMIT_COLUMN,64)
            functions={'max','min','sum','count','avg','total','coalesce','ifnull','nullif','iif','abs','round','cast',
                       'lag','lead','row_number','dense_rank','rank','first_value','last_value','nth_value','length',
                       'substr','instr','printf','group_concat','lower','upper','typeof','trim','sign','floor','ceil',
                       'json','json_array','json_object','json_extract','json_set','json_insert','json_replace','json_remove',
                       'json_type','json_array_length','json_patch','json_group_array','json_group_object','format','likely','unlikely','mod','power','pow','->','->>'}
            def authorize(op,a,b,dbname,source):
                allow=(op in (sqlite3.SQLITE_SELECT,sqlite3.SQLITE_RECURSIVE) or
                       op==sqlite3.SQLITE_READ and (a in tables or a in {'json_each','json_tree'}) or op==sqlite3.SQLITE_FUNCTION and b in functions)
                return sqlite3.SQLITE_OK if allow else sqlite3.SQLITE_DENY
            db.set_authorizer(authorize)
            ticks=iter(range(1500))
            db.set_progress_handler(lambda:int(next(ticks,None) is None),1000)
            actual=db.execute(query).fetchmany(len(expected)+1)
            hit=actual==expected
            detail='逐行一致'
            if not hit:
                idx=next((i for i,(x,y) in enumerate(zip(expected,actual)) if x!=y),min(len(actual),len(expected)))
                detail=f'第 {idx+1} 行：预期 {expected[idx:idx+1]}，实际 {actual[idx:idx+1]}'
        except (sqlite3.Error, MemoryError, ValueError) as e:
            hit,detail=False,str(e)[:150]
        finally:
            db.close()
        checks.append(dict(label=f'隐藏数据 {seed+1:02}',ok=hit,detail=detail))
    return checks

