import json
from pathlib import Path
import tempfile
import threading
import unittest

from studio_run import new_report, run, summary
from studio_challenge import TASKS, grade
from studio_challenge_tools import TOOLS
from test_challenge import QUERIES, actions


class AssessmentTests(unittest.TestCase):
    def exercise(self,alter=None,model='gpt-6.2-astra'):
        planned={t['id']:t for t in TASKS}
        tool_map={t['id']:t for t in TOOLS}
        def send(job,target):
            i=job['id']
            if i in planned:
                task=planned[i]
                answer={'sql':QUERIES[i]} if i in QUERIES else task['expected']
            elif i.split('-')[0] in tool_map:
                tid,turn=i.split('-')
                answer=actions(tool_map[tid])[int(turn)-1]
            else:
                answer=job.get('challenge','OK')
            row=dict(ok=True,answer=answer if isinstance(answer,str) else json.dumps(answer),
                     http=200,ttft=.25,e2e=1,endpoint_completion_tps=20,
                     usage=dict(input=200,completion=20,cached=150 if job.get('condition')=='exact' else None))
            return (alter(job,row) if alter else row)
        r=new_report(model)
        with tempfile.TemporaryDirectory() as d:
            run(r,threading.Event(),'offline-test-key',Path(d),send)
            return json.loads((Path(d)/(r['id']+'.json')).read_text(encoding='utf8'))

    def test_complete_full_run(self):
        r=self.exercise()
        s=r['summary']
        self.assertEqual((r['status'],s['total'],s['graded'],s['speed_n']),('完成',100,r['planned'],3))
        self.assertEqual((s['cache']['hits'],s['cache']['known'],s['cache']['attempted']),(2,2,4))
        self.assertEqual(s['tps'],20)
        self.assertEqual(s['priced'],s['attempted'])
        self.assertGreater(s['price'][1],s['price'][0])
        self.assertEqual(s['attempted'], 1 + len(TASKS) + sum(len(actions(t)) for t in TOOLS) + 3 + 8)
        self.assertEqual(s['diagnostics']['full'],r['planned'])
        self.assertEqual(s['profile']['overall']['full_rate'], 100)
        self.assertEqual(len(r['measurement']['form_sha256']),64)

    def test_incomplete_has_range(self):
        r=self.exercise(lambda job,row:dict(row,ok=False,error='network') if job['id']=='R21' else row)
        self.assertIsNone(r['summary']['total'])
        self.assertEqual(r['summary']['graded'],r['planned']-1)
        self.assertEqual(r['summary']['diagnostics']['missing'],1)
        self.assertEqual(r['summary']['bounds'],[99.17,100])

    def test_stop_on_auth(self):
        r=self.exercise(lambda j,r:dict(ok=False,http=401,error='unauthorized'))
        self.assertEqual(r['status'],'未完成')
        self.assertEqual(len(r['requests']),1)
        self.assertIsNone(r['summary']['price'])

    def test_wrong_sql_and_forbidden_sql(self):
        t=TASKS[0]
        self.assertFalse(all(i['ok'] for i in grade(t,json.dumps({'sql':'select team,1 from events'}))))
        self.assertFalse(any(i['ok'] for i in grade(t,json.dumps({'sql':'delete from events'}))))

    def test_reference_needs_fields(self):
        t=next(t for t in TASKS if t['id']=='P23')
        self.assertFalse(any(i['ok'] for i in grade(t,'{}')))

    def test_truncation_and_explicit_cache_zero(self):
        def change(job,row):
            if job['id']=='R22':return dict(row,ok=False,finish='max_output_tokens')
            if job.get('condition'):row['usage']['cached']=0
            return row
        r=self.exercise(change,model='new-model')
        self.assertEqual(r['summary']['total'],99.17)
        self.assertEqual(r['summary']['diagnostics']['truncated'],1)
        self.assertEqual(r['summary']['cache']['rate'],0)
        self.assertIsNone(r['summary']['price'])

if __name__=='__main__':
    unittest.main()

