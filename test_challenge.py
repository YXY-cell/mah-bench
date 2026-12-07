import copy
import json
import unittest

from studio_challenge import TASKS, grade
from studio_challenge_sql import judge_sql
from studio_challenge_tools import TOOLS, CaseSession

QUERIES={
'X51':'''WITH RECURSIVE
 sizes(n) AS (SELECT count(*) FROM vertices),
 masks(m) AS (VALUES(0) UNION ALL SELECT m+2 FROM masks,sizes WHERE m+2<(1<<(n-1))),
 reach(m,v) AS (
   SELECT m,0 FROM masks UNION
   SELECT r.m,a.b FROM reach r JOIN arcs a ON a.a=r.v WHERE (r.m & (1<<a.b))=0),
 cuts AS (
   SELECT m,(SELECT coalesce(sum(cost),0) FROM vertices WHERE (m & (1<<id))!=0) cost,
            (SELECT count(*) FROM vertices WHERE (m & (1<<id))!=0) k
   FROM masks,sizes WHERE NOT EXISTS(SELECT 1 FROM reach WHERE reach.m=masks.m AND v=n-1)),
 winners AS (SELECT * FROM cuts WHERE (cost,k)=(SELECT cost,k FROM cuts ORDER BY cost,k LIMIT 1))
 SELECT cost,k,count(*),(SELECT coalesce(sum(1<<id),0) FROM vertices
 WHERE NOT EXISTS(SELECT 1 FROM winners WHERE (m & (1<<id))=0)) FROM winners GROUP BY cost,k''',
'X52':'''WITH RECURSIVE paths(mask,x,y,ord) AS (
   VALUES(0,0,0,'') UNION ALL
   SELECT mask | (1<<o.id),CASE w WHEN 0 THEN val ELSE x END,
          CASE w WHEN 1 THEN val ELSE y END,ord || o.id
   FROM paths JOIN ops o ON (mask & (1<<o.id))=0
   WHERE CASE r WHEN 0 THEN x ELSE y END=need AND NOT EXISTS
   (SELECT 1 FROM before_op p WHERE p.b=o.id AND (mask & (1<<p.a))=0)),
 complete AS (SELECT ord FROM paths WHERE length(ord)=(SELECT count(*) FROM ops)),
 pos AS (SELECT id,instr(ord,cast(id AS TEXT)) p FROM ops CROSS JOIN complete)
 SELECT o.id,count(p),min(p),max(p),coalesce(sum(DISTINCT (1<<(p-1))),0)
 FROM ops o LEFT JOIN pos ON pos.id=o.id GROUP BY o.id ORDER BY o.id''',
'R24':'''WITH RECURSIVE p(i,mask,a,b,c) AS (VALUES(0,0,0,0,0)
 UNION ALL SELECT d.i,mask*2+(v=1),a+v*x,b+v*y,c+v*z FROM p JOIN pairs d ON d.i=p.i+1
 CROSS JOIN (SELECT 1 v UNION ALL SELECT -1)), o(name,stat) AS (
 SELECT 'x',abs(sum(x)) FROM pairs UNION ALL SELECT 'y',abs(sum(y)) FROM pairs UNION ALL SELECT 'z',abs(sum(z)) FROM pairs),
 w AS (SELECT mask,name,stat,max(CASE name WHEN 'x' THEN abs(a) WHEN 'y' THEN abs(b) ELSE abs(c) END)
 OVER(PARTITION BY mask ORDER BY stat DESC,name ROWS BETWEEN CURRENT ROW AND UNBOUNDED FOLLOWING) mx
 FROM p CROSS JOIN o WHERE i=(SELECT max(i) FROM pairs)),
 t AS (SELECT name,stat,sum(mx>=stat) raw,count(*) n FROM w GROUP BY name,stat)
 SELECT name,stat,raw,max(raw) OVER(ORDER BY stat DESC,name),n FROM t ORDER BY stat DESC,name''',
'X04':'''WITH RECURSIVE st(i,p,b,v,receipts,seen,undone,s,d,q,status) AS (
 SELECT 0,0,'[7,11,5,17,0]','[0,0,0,0,0]','{}','{}','{}',0,0,0,''
 UNION ALL SELECT t.seq,1,b,v,receipts,seen,undone,
 CASE op WHEN 'U' THEN json_extract(receipts,'$.'||ref||'[1]') ELSE src END,
 CASE op WHEN 'U' THEN json_extract(receipts,'$.'||ref||'[0]') ELSE dst END,
 CASE op WHEN 'U' THEN json_extract(receipts,'$.'||ref||'[2]') ELSE qty END,''
 FROM st JOIN trans t ON t.seq=i+1 WHERE p=0
 UNION ALL SELECT i,2,b,v,receipts,seen,undone,s,d,q,
 CASE WHEN json_extract(seen,'$.'||id) THEN 'DUP'
 WHEN op='U' AND (s IS NULL OR json_extract(undone,'$.'||ref)) THEN 'REF'
 WHEN s=d OR q<=0 THEN 'BAD'
 WHEN json_extract(v,'$['||s||']')!=vs OR json_extract(v,'$['||d||']')!=vd THEN 'VER'
 WHEN json_extract(b,'$['||s||']')<q THEN 'LOW' ELSE 'OK' END FROM st JOIN trans t ON t.seq=i WHERE p=1
 UNION ALL SELECT i,0,
 CASE WHEN status='OK' THEN json_set(b,'$['||s||']',json_extract(b,'$['||s||']')-q,'$['||d||']',json_extract(b,'$['||d||']')+q) ELSE b END,
 CASE WHEN status='OK' THEN json_set(v,'$['||s||']',vs+1,'$['||d||']',vd+1) ELSE v END,
 CASE WHEN status='OK' AND op='M' THEN json_set(receipts,'$.'||id,json_array(s,d,q)) ELSE receipts END,
 CASE WHEN status='OK' THEN json_set(seen,'$.'||id,1) ELSE seen END,
 CASE WHEN status='OK' AND op='U' THEN json_set(undone,'$.'||ref,1) ELSE undone END,
 s,d,q,status FROM st JOIN trans t ON t.seq=i WHERE p=2)
 SELECT i,status,json_extract(b,'$[0]'),json_extract(v,'$[1]') FROM st WHERE p=0 AND i>0 ORDER BY i''',
'X01':'''SELECT o.id,e.id,e.cents FROM orders o LEFT JOIN events e ON e.id=(
 SELECT v.id FROM events v WHERE v.sku=o.sku AND v.effective<=o.at AND v.recorded<=o.cut
 AND v.voided=0 AND NOT EXISTS (SELECT 1 FROM events w WHERE w.sku=v.sku AND w.effective=v.effective
 AND w.recorded<=o.cut AND (w.recorded,w.id)>(v.recorded,v.id))
 ORDER BY v.effective DESC LIMIT 1) ORDER BY o.id''',
'X02':'''WITH ends(t,x) AS (SELECT team,a FROM slots UNION SELECT team,b FROM slots UNION SELECT team,a FROM blocks
 UNION SELECT team,b FROM blocks), intervals AS (SELECT t,x,lead(x) OVER(PARTITION BY t ORDER BY x) y FROM ends),
 rates AS (SELECT t,x,y,(SELECT rate FROM slots WHERE team=t AND a<=x AND x<b ORDER BY priority DESC,id LIMIT 1) rate,
 EXISTS(SELECT 1 FROM blocks WHERE team=t AND a<=x AND x<b) blocked FROM intervals),
 flag AS (SELECT *, (rate IS NOT NULL AND NOT blocked AND y IS NOT NULL) active FROM rates),
 spans AS (SELECT *,lag(active,1,0) OVER(PARTITION BY t ORDER BY x) prev FROM flag)
 SELECT t,sum(CASE WHEN active THEN y-x ELSE 0 END),sum(CASE WHEN active THEN rate*(y-x) ELSE 0 END),
 sum(active AND NOT prev) FROM spans WHERE t IN(SELECT team FROM slots) GROUP BY t ORDER BY t''',
'X03':'''WITH RECURSIVE path(dst,arrival,num,cost,biggest) AS (
 SELECT dst,arr,1,fare,fare FROM legs WHERE src='A' AND dep>=0 AND arr<=30
 UNION ALL SELECT l.dst,l.arr,num+1,cost+fare,max(biggest,fare) FROM path JOIN legs l ON path.dst=l.src
 WHERE dep>=arrival+2 AND num<4 AND arr<=30)
 SELECT cost-biggest,arrival,num FROM path WHERE dst='D' ORDER BY 1,2,3 LIMIT 1'''
}

def actions(task):
    return ([{'catalog':True}]+[{'read':k} for k in task['needed']]+
            [{'commit':{'rev':task['docs'][task['book']]['rev'],'values':task['values']}},{'answer':task['final']}])

class ChallengeTests(unittest.TestCase):
    def test_sql_reference_and_mutations(self):
        variants={'X51':('ORDER BY cost,k','ORDER BY cost DESC,k'),'X52':('CASE r WHEN 0 THEN x ELSE y END=need','1=1'),
                  'X01':('v.voided=0','1=1'),'X02':('priority DESC,id','priority ASC,id'),'X03':('arrival+2','arrival'),
                  'R24':('mx>=stat','mx>stat'),'X04':("op='U' AND (s IS NULL OR json_extract(undone,'$.'||ref))","op='U' AND s IS NULL")}
        for k,query in QUERIES.items():
            with self.subTest(k=k):
                checks=judge_sql(k,query)
                self.assertTrue(all(c['ok'] for c in checks),checks)
                mutant=query.replace(*variants[k])
                self.assertNotEqual(query,mutant)
                self.assertFalse(all(c['ok'] for c in judge_sql(k,mutant)))

    def test_reference_tool_and_mutations(self):
        for t in TOOLS:
            trace=actions(t)
            for mode in ('ok','skip','stale','incorrect'):
                with self.subTest(case=t['id'],mode=mode):
                    session=CaseSession(t)
                    steps=copy.deepcopy(trace)
                    if mode=='skip':del steps[-3]
                    if mode=='stale':steps[-2]['commit']['rev']-=1
                    if mode=='incorrect':steps[-2]['commit']['values']={}
                    for step in steps:session.apply(json.dumps(step))
                    checks=session.checks()
                    self.assertEqual(all(c['ok'] for c in checks),mode=='ok')
                    self.assertEqual(checks[-1]['ok'],mode=='ok')

    def test_known_nontrivial_answers(self):
        byid={t['id']:t for t in TASKS}
        for code,key,expected in [('R21','strict',12),('R21','ties',6),('P21','commits',[20,24]),('R23','sign_identified',False),('D21','allocation','CABABAAC'),('D22','route','ABDEF')]:
            self.assertEqual(byid[code]['expected'][key],expected)
            self.assertFalse(all(c['ok'] for c in grade(byid[code],'{}')))

