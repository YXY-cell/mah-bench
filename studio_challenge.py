"""MAH-6.0 challenge form. All models receive the same inputs and decision budgets."""
import itertools
import json
from collections import Counter, defaultdict
from fractions import Fraction
from statistics import median

from score import extract
from general_v3_tasks import TASKS as EXTENDED_TASKS
from studio_frontend import TASKS as FRONT_TASKS, grade_front
from v4_bank import TASKS as BANK_TASKS, grade_v4
from studio_challenge_sql import SPECS, judge_sql
from v5_bank import TASKS as V5_TASKS, SQL_LEVELS
from v5_policy import grade_policy
from v6_inference import TASKS as INFERENCE
from v6_applied import TASKS as APPLIED

VERSION='MAH-6.0'
GROUPS = {
    'frontend': ('前端实现', 10), 'backend': ('后端实现', 10), 'project': ('项目理解', 10),
    'research': ('科研分析', 10), 'daily': ('规划优化', 10),
    'tools': ('多轮工具', 10), 'grounding': ('证据与不确定性', 10),
    'instruction': ('语言与指令', 10), 'reasoning': ('数理推断', 10),
    'adaptation': ('规则学习与迁移', 10),
}
def show(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':'))


def problem(code,group,title,brief,expected):
    return dict(id=code,group=group,title=title,prompt=brief+'\n只交 JSON 对象，字段为 '+', '.join(expected)+'。',expected=expected)


def lease():
    log=[
        (0,'x','take','A'),(1,'y','take','B'),(2,'x','ack',0),(3,'x','renew',1),
        (4,'y','take','C'),(5,'y','take','C'),(6,'y','ack',1),(7,'x','renew',1),
        (7,'x','take','B'),(8,'x','ack',1),(8,'y','renew',2),(9,'y','ack',1),
        (10,'z','take','Z'),(11,'x','ack',2),(11,'x','take','D'),(12,'y','ack',2),
        (14,'z','renew',1),(14,'z','take','W'),(15,'z','ack',1),(15,'z','ack',2),
        (16,'x','ack',3),(17,'x','take','E'),(18,'x','ack',3),(19,'x','ack',4)]
    jobs={}
    accepted=[];commits=[]
    for i,(t,k,op,arg) in enumerate(log,1):
        gen,end,done=jobs.get(k,(0,-1,False))
        if done:continue
        if op=='take' and t>=end: gen+=1;end=t+4
        elif op=='renew' and gen==arg and t<end:end=t+4
        elif op=='ack' and gen==arg and t<end:done=True;commits.append(i)
        else:continue
        jobs[k]=gen,end,done
        accepted.append(i)
    return problem('P21','project','跨进程租约与过期确认',
        '三个模块的生产实现如下。store 给每个新任务 generation=0、未领取；worker.take 只在未完成且无有效租约时接纳，代号+1，expiry=t+4。'
        'transport.renew 仅在未完成、代号等于当前且 t<expiry 时把 expiry 改成 t+4；sink.ack 同条件完成，完成后不可重开。'
        '同一时刻按日志顺序。日志每行为 [t,任务,操作,参数]，take 参数是进程，其余是代号。'+show(log)+
        '。给 accepted（所有成功操作的一基行号）、commits（实际完成的一基行号）、gens（按 x,y,z 的最终代号）。',
        dict(accepted=accepted,commits=commits,gens=[jobs[k][0] for k in 'xyz']))


def build_graph():
    deps={'A':[],'B':['A'],'C':['A'],'D':['B'],'E':['B','C'],'F':['C'],'G':['D','E'],'H':['E','F'],'I':['G','H']}
    old={'A':'a','B':'b','C':'c','D':'d','E':'e','F':'f','G':'g','H':'h','I':'i'}
    changes={'A':'a','C':'c2','D':'d2','F':'f','G':'g','H':'h2'}
    def simulate(touched):
        ran=[];published=[];dirty=set()
        for node,parents in deps.items():
            if node in touched or dirty.intersection(parents):
                ran.append(node)
                value=changes.get(node,old[node])
                if value!=old[node]:
                    dirty.add(node);published.append(node)
        return ran,published
    ran,changed=simulate({'A','C','D'})
    return problem('P22','project','增量构建的跨模块失效',
        '图中键依赖其数组元素：'+show(deps)+'。调度策略 R2：显式 touch 必跑。其余节点仅当有直接父节点输出摘要发生变化才跑；同一轮每节点最多一次。'
        '文档 R1 曾说所有后代重建，生产锁定 R2。旧摘要 '+show(old)+'。重编时摘要以此覆盖表为准，未列者同旧值：'+show(changes)+
        '。本轮 touch A,C,D。另有独立反事实：仅 touch A。求 run（本轮重编节点）、changed（本轮发布新摘要节点）、'
        'other（反事实重编节点）、unseen（本轮没有任何重编父节点且未 touch 的节点）。所有数组按字母序。',
        dict(run=ran,changed=changed,other=simulate({'A'})[0],unseen=[n for n,p in deps.items() if n not in {'A','C','D'} and not set(p).intersection(ran)]))


def operational():
    return problem('P23','project','事务可见性与断点恢复',
        '跨文件快照：inbox 唯一键(tenant,msg)，每个入站事务原子插入 inbox 与 outbox。relay 发送后才在另一个事务标 outbox.done；'
        'broker 至少一次，每次投递分配全新 delivery_id，保留原始 tenant,msg。worker 去重键仅 delivery_id，原子写去重记录与 ledger，随后独立提交消费位点。'
        '实际时序：租户 A 的 m7 入站两次；第一次 outbox 发布成 d1 后 relay 崩溃未标记。重启再发布为 d2 并标记。'
        'd1 落账后消费者在位点提交前崩溃，broker 将它再次投递成 d3；d2、d3 均正常落账。随后租户 B 的 m7 以 d4 正常完成。'
        '求 inbox_rows、ledger_rows、A_rows、fixed_rows（仅将 worker 去重键改成 tenant,msg 后重放全程的总入账行数）、'
        'wrong_fix_B（若仅以 msg 去重，B 能入账几行）、atomic_pair（修复后须同事务的两个写操作，从 dedup,ledger,offset,broker 按字母序选）。',
        dict(inbox_rows=2,ledger_rows=4,A_rows=3,fixed_rows=2,wrong_fix_B=0,atomic_pair=['dedup','ledger']))


def permutation():
    blocks=[[11,15,7,22],[30,9,17,14],[6,14,23,18]]
    selected=[(0,3),(0,2),(1,2)]
    def contrast(values,pair):
        return sum(v if i in pair else -v for i,v in enumerate(values))
    obs=sum(contrast(vals,idx) for vals,idx in zip(blocks,selected))
    perm=[sum(contrast(vals,idx) for vals,idx in zip(blocks,allocation)) for allocation in
          itertools.product(itertools.combinations(range(4),2),repeat=3)]
    return problem('R21','research','分块随机试验的精确检验',
        '三个独立随机区组，各四个单位，恰好两个等概率分到处理组。观察结局按单位次序为 '+show(blocks)+
        '；各区组实际处理单位（一基）为 [[1,4],[1,3],[2,3]]。sharp null 下固定所有结局。'
        '统计量 S 为三个区组“处理组结局之和减对照组结局之和”的总和。双侧以 |S|>=|Sobs| 计，包含相等，不加一。'
        '求 Sobs、allocations（可能分配数）、strict（严格大于的分配数）、ties（恰等的分配数，均比较绝对值）、'
        'p（双侧 p 值，保留六位小数）。',
        dict(Sobs=obs,allocations=len(perm),strict=sum(abs(x)>abs(obs) for x in perm),
             ties=sum(abs(x)==abs(obs) for x in perm),p=round(sum(abs(x)>=abs(obs) for x in perm)/len(perm),6)))


def clean_pairs():
    rows=[]
    for i in range(1,19):
        for arm in ('A','B'):
            v=(i*37)%91+35+(i%4*4 if arm=='A' else 13-i%5)
            rows.append([i,arm,1,v,'warm' if (i+(arm=='B'))%6 else 'cold','ok'])
            if (i+(arm=='A'))%4==0:
                rows += [[i,arm,2,v-7,'warm','timeout' if i%3==0 else 'ok']]
    rows=rows[1::2]+rows[::2]
    latest={}
    for i,a,g,v,s,flag in rows:
        if (i,a) not in latest or g>latest[i,a][0]:latest[i,a]=(g,v,s,flag)
    pairs=[]
    for i in range(1,19):
        a,b=latest[i,'A'],latest[i,'B']
        if all(x[2:] == ('warm','ok') for x in (a,b)):
            pairs.append((i,a[1]-b[1]))
    vals=[v for _,v in pairs]
    return problem('R22','research','从修订记录重建配对分析',
        '原始行 [subject,arm,revision,毫秒,缓存状态,status]，顺序无意义。'+show(rows)+
        '。预注册：每个 subject×arm 先取最高 revision，即使无效也不可退回。仅保留双臂都是 warm、ok 的 subject；差值为 A-B。'
        '求 ids（保留 subject 升序）、median_delta、sum_delta、positive（严格正差对数）、leave_one_range（逐次删一对后各中位数的最小和最大值）。',
        dict(ids=[i for i,_ in pairs],median_delta=median(vals),sum_delta=sum(vals),positive=sum(v>0 for v in vals),
             leave_one_range=[min(median(vals[:i]+vals[i+1:]) for i in range(len(vals))),max(median(vals[:i]+vals[i+1:]) for i in range(len(vals)))]))


def missing():
    data=[(40,8,21,35,4,22),(25,7,10,30,12,9),(50,4,32,45,9,23)]
    weights=[Fraction(1,5),Fraction(3,10),Fraction(1,2)]
    lower=upper=cc=0
    for w,(at,ma,ya,bt,mb,yb) in zip(weights,data):
        lower+=w*(Fraction(ya,at)-Fraction(yb+mb,bt))
        upper+=w*(Fraction(ya+ma,at)-Fraction(yb,bt))
        cc+=w*(Fraction(ya,at-ma)-Fraction(yb,bt-mb))
    return problem('R23','research','缺失结局下的可识别界限',
        '三个层的目标权重为 .2、.3、.5。各行 [A总数,A失访,A已知成功,B总数,B失访,B已知成功]：'+show(data)+
        '。二元结局，失访机制未知。目标量为固定权重的层内 A 成功率减 B 成功率。求 sharp_lower、sharp_upper、'
        'complete_case（按同一权重汇总仅已知结局的点估计），均为小数，精确到六位；sign_identified 填布尔。',
        dict(sharp_lower=round(float(lower),6),sharp_upper=round(float(upper),6),complete_case=round(float(cc),6),sign_identified=bool(lower>0 or upper<0)))


def shopping():
    prices=[58,46,81,39,67,24,73,35]
    opts=[]
    for labels in itertools.product(range(3),repeat=len(prices)):
        if not all(i in labels for i in range(3)):continue
        sums=[sum(v for v,l in zip(prices,labels) if l==i) for i in range(3)]
        if any(s>200 for s in sums):continue
        discount=[min(47,sums[0]//4) if sums[0]>=120 else 0,38 if sums[1]>=133 else 0,26 if sums[2]>=88 else 0]
        net=[s-d for s,d in zip(sums,discount)]
        fees=[0 if n>=110 else f for n,f in zip(net,[9,13,6])]
        opts.append((sum(net)+sum(fees),sum(fees),''.join('ABC'[i] for i in labels),sums,discount))
    pay,fees,allocation,sums,discount=min(opts)
    return problem('D21','daily','优惠券、运费与拆单最优解',
        '八件货价格按编号依次为 '+show(prices)+'。每件恰选 A/B/C 中一家，每家至少一件，各自原价小计不能超过 200。'
        'A 满120减原价的四分之一（向下取整，最多47）；B 满133减38；C 满88减26。折后小计至少110免运，'
        '否则 A/B/C 各收9/13/6。先最小化总付款，再最小化总运费，最后选分配字符串字典序最小（A<B<C，按物品编号）。'
        '求 pay、shipping、allocation、subtotals、discounts（两数组均按 A/B/C）。',
        dict(pay=pay,shipping=fees,allocation=allocation,subtotals=sums,discounts=discount))


def schedule():
    # Enumerate legal service orders; waiting never improves an earlier-arrival schedule.
    stops={'A':(12,46,8,11),'B':(20,68,11,15),'C':(36,79,6,9),'D':(25,82,14,17),'E':(52,91,10,13),'F':(67,105,9,15)}
    dist=[[0,8,12,17,15,25,23],[8,0,6,9,12,14,17],[12,6,0,8,7,12,14],[17,9,8,0,6,8,11],[15,12,7,6,0,6,9],[25,14,12,8,6,0,5],[23,17,14,11,9,5,0]]
    candidates=[]
    for n in range(1,7):
        for route in itertools.permutations(stops,n):
            t=0;prev=0;starts=[];points=0
            for k in route:
                if k=='E' and 'B' not in route[:len(starts)]:break
                idx=ord(k)-64
                a,b,d,p=stops[k]
                start=max(t+dist[prev][idx],a)
                t=start+d
                if t>b:break
                starts.append(start);prev=idx;points+=p
            else:
                end=t+dist[prev][0]
                if end<=112:candidates.append((-points,end,''.join(route),starts))
    neg,end,route,starts=min(candidates)
    return problem('D22','daily','限时往返的预约优化',
        '从基地 O 于第 0 分钟出发，112 分钟内返 O。每处最多一次，可跳过。各站 [最早开始,最晚完成,办理时长,收益] '+show(stops)+
        '。走 E 前必须已办完 B。行列 OABCDEF 的两两直达时间 '+show(dist)+'，只在基地及实际办理站间直达。'
        '先最大化总收益，再最早返程，再按站名字典序最小。每站取最早可行开始时间。求 points、return_min、route（不含 O 的连续字母）、starts。',
        dict(points=-neg,return_min=end,route=route,starts=starts))


SQL_TASKS = [
    dict(id=code, group='research' if code == 'R24' else 'backend', title=title, prompt=spec+
         ' 提交 {"sql":"..."}。SQLite 单条只读 SELECT/WITH，可用窗口函数、递归 CTE 与常规标量函数。'
         '须适用于所有满足约束的输入。查询上限 16000 字符，每组数据最多约 150 万条虚拟机指令。')
    for code, (title, spec) in SPECS.items()
]
_CORE = [lease(), build_graph(), operational(), permutation(), clean_pairs(), missing(), shopping(), schedule()]
_LEVELS = {
    '进阶': 'F41 F42 F43 P22 P23 R41 G32 G33 G41 I31 I32 I33 E42 E43',
    '高难': 'X01 X02 X03 E41 P21 P41 R21 R22 R23 D21 D22 G31 I41 Q31 Q32 Q33 Q41 A31 A32 A33 A41 X64',
    '极限': 'X04 R24 X61 X62 X63',
}
_BY_ID = {tid: level for level, ids in _LEVELS.items() for tid in ids.split()} | SQL_LEVELS


def with_level(task):
    if 'level' in task:
        return task
    return dict(task, level=_BY_ID[task['id']])


TASKS = [with_level(t) for t in SQL_TASKS + _CORE + EXTENDED_TASKS + FRONT_TASKS +
         BANK_TASKS + V5_TASKS + INFERENCE + APPLIED]

BANK_IDS = {t['id'] for t in BANK_TASKS}


def matches(actual,expected):
    if type(expected) is int:
        return type(actual) in (float,int) and actual == expected
    if type(expected) is float:
        return type(actual) in (float,int) and expected-1e-6 <= actual <= expected+1e-6
    if isinstance(expected,dict):
        return isinstance(actual,dict) and set(actual)==set(expected) and all(matches(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):
        return isinstance(actual,list) and len(actual)==len(expected) and all(matches(a,b) for a,b in zip(actual,expected))
    return type(actual) is type(expected) and actual==expected


def grade(task,answer):
    if task['group']=='frontend':
        return grade_front(task,answer)
    if task['id'] in BANK_IDS:
        return grade_v4(task,answer)
    obj=extract(answer)
    obj=obj if isinstance(obj,dict) else {}
    if task['id'] == 'A52':
        return grade_policy(obj)
    if task['id'] in SPECS:
        return judge_sql(task['id'],obj.get('sql'))
    if task['id']=='D22' and isinstance(obj.get('starts'),dict) and isinstance(obj.get('route'),str):
        route=obj['route']
        if set(obj['starts'])==set(route) and len(set(route))==len(route):
            obj['starts']=[obj['starts'][stop] for stop in route]
    return [dict(label=k,ok=k in obj and matches(obj[k],v),detail=f'预期 {show(v)} · 返回 {show(obj[k])[:180]}' if k in obj else '缺少字段')
            for k,v in task['expected'].items()]

