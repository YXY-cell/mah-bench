"""Held-out state-machine and exact-inference tasks, independent of candidate SQL."""
from collections import Counter
from itertools import product
import random

EXTRA={
 'X04':('双端版本控制与一次性冲正',
  'trans(seq INTEGER,id INTEGER,op TEXT,src INTEGER,dst INTEGER,qty INTEGER,vs INTEGER,vd INTEGER,ref INTEGER)。seq 从 1 连续。'
  '五个账户 0..4 的初始余额为 [7,11,5,17,0]，版本均为 0。按 seq 回放，每行先查 id 是否曾成功，若是结果 DUP，优先于其他判断。'
  'op=M 按 src→dst 转 qty；op=U 忽略本行 src,dst,qty，必须用 ref 找一个已成功且尚未冲正的 M，否则 REF；有效 U 按该原交易的反方向全额转回。'
  '对 M 和有效 U 按下列优先级判断：转出与转入相同或数量<=0 为 BAD；本次实际转出、转入账户的当前版本不等于 vs、vd 为 VER；'
  '转出余额不足为 LOW；其余为 OK。仅 OK 转移余额并将两端版本各加一，记住本行 id；成功的 U 另标记原交易已冲正。失败不消耗 id 或 ref。'
  '非空表，id/ref 均为非负整数，输入账户均合法，op 仅 M/U。输出每行 seq、结果字符串、账户0当前余额、账户1当前版本，按 seq 升序。可用 SQLite JSON 函数。'),
 'R24':('共享符号置换与多终点校正',
  'pairs(i INTEGER,x INTEGER,y INTEGER,z INTEGER)，i 为从 1 连续的配对编号，2..8 对；每列为三个终点的有符号配对差。'
  '每个终点的观察统计量是其列和的绝对值。将终点按观察统计量降序排列，平局按 x,y,z。枚举全部 2^n 个配对符号分配，'
  '一次分配中，同一行的三个终点共用一个符号。统计量同样取绝对和。按前述观察顺序，第 k 步在尚余终点中取置换统计量的最大值，'
  '统计它 >= 第 k 个观察统计量的分配数 raw_k。令 adj_k 为从第 1 步到第 k 步 raw 的累积最大值。'
  '输出终点名、观察统计量、raw_k、adj_k、总分配数，按步骤顺序。分子用整数，无加一修正，即使全零也保留。')
}

def payroll(seed):
    rng=random.Random(seed+820)
    events=[];results=[];balances=[7,11,5,17,0];versions=[0]*5
    consumed=set();receipts={};undone=set()
    def emit(ident,op,src,dst,amount,vs,vd,ref):
        seq=len(events)+1
        events.append((seq,ident,op,src,dst,amount,vs,vd,ref))
        if ident in consumed: status='DUP'
        elif op=='U' and (ref not in receipts or ref in undone):status='REF'
        else:
            if op=='U':
                dst,src,amount=receipts[ref]
            if src==dst or amount<=0:status='BAD'
            elif (versions[src],versions[dst])!=(vs,vd):status='VER'
            elif balances[src]<amount:status='LOW'
            else:
                status='OK';consumed.add(ident)
                balances[src]-=amount;balances[dst]+=amount
                versions[src]+=1;versions[dst]+=1
                if op=='U':undone.add(ref)
                else:receipts[ident]=(src,dst,amount)
        results.append((seq,status,balances[0],versions[1]))
    for args in [(1,'M',0,1,4,0,0,0),(2,'M',1,2,14,1,0,0),(3,'U',4,4,0,2,1,1),
                 (4,'U',0,0,0,1,2,2),(3,'U',4,4,0,3,1,1),(3,'U',0,0,0,0,0,3),(5,'U',0,0,0,0,0,1)]:
        emit(*args)
    for i in range(29):
        op=rng.choice('MMMU');s,d=rng.sample(range(5),2)
        ref=rng.choice(list(receipts))
        vs,vd=(versions[s],versions[d]) if op=='M' else (versions[receipts[ref][1]],versions[receipts[ref][0]])
        emit(rng.choice([i+6,i+6,rng.randrange(i+6)]),op,s,d,rng.randrange(0,10),vs+rng.choice([0,0,0,1]),vd,ref)
    return {'trans':events},results

def sign_flips(seed):
    rng=random.Random(370+seed); n=2+seed%7
    data=[tuple(rng.randint(-5,7) for _ in range(3)) for _ in range(n)]
    if seed%6==0:data=[(0,0,0)]*n
    if seed%6==1:data=[(x,-x,z) for x,_,z in data]
    observed=[abs(sum(row[k] for row in data)) for k in range(3)]
    order=sorted(range(3),key=lambda k:(-observed[k],k))
    raw=Counter()
    for signs in product((-1,1),repeat=n):
        stat=[abs(sum(s*r[k] for s,r in zip(signs,data))) for k in range(3)]
        for pos,k in enumerate(order):
            raw[k]+=max(stat[j] for j in order[pos:])>=observed[k]
    counted=0;expected=[]
    for k in order:
        counted=max(counted,raw[k])
        expected.append(('xyz'[k],observed[k],raw[k],counted,2**n))
    return {'pairs':[(i,*r) for i,r in enumerate(data,1)]},expected

