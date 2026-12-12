import json
import threading
import unittest
from collections import Counter
from contextlib import ExitStack
from unittest.mock import patch

import studio_run
from studio_exam import EXAMS, LEVELS, questions, grade_exam


class ExamTests(unittest.TestCase):
    def test_banks(self):
        topics={'cs408':{'数据结构','计算机组成原理','操作系统','计算机网络'},
                'math1':{'高等数学','线性代数','概率论与数理统计'}}
        for suite in EXAMS:
            bank=questions(suite)
            self.assertEqual(len({q['question'] for q in bank}),50)
            self.assertEqual(Counter(q['level'] for q in bank),LEVELS)
            for level in LEVELS:
                self.assertEqual({q['topic'] for q in bank if q['level']==level},topics[suite])
            for q in bank:
                self.assertTrue(q['explanation'].strip() and q['point'].strip())
                self.assertFalse(grade_exam(q,'{"answer":false}')[0]['ok'])
                self.assertFalse(grade_exam(q,'{}')[0]['ok'])
                if isinstance(q['answer'],list):
                    self.assertFalse(grade_exam(q,json.dumps({'answer':q['answer']+[0]}))[0]['ok'])

    def test_mock_runs_score_each_paper_independently(self):
        for suite in EXAMS:
            r=studio_run.new_report('offline',suite)
            bank={q['id']:q for q in questions(suite)}
            def send(job,target):
                q=bank.get(job['id'])
                if q:
                    self.assertEqual(job['prompt'],q['prompt'])
                return dict(ok=True,http=200,answer=json.dumps({'answer':q['answer']}) if q else 'OK')
            with patch.object(studio_run,'save',side_effect=lambda report,_:report.update(summary=studio_run.summary(report))):
                studio_run.run(r,threading.Event(),'offline-test-key',transport=send)
            self.assertEqual((r['status'],r['summary']['total'],len(r['requests'])),('完成',100,51))
            self.assertEqual([q['id'] for q in r['results']],list(bank))
            r['results'][0]['points']=None
            self.assertEqual(studio_run.summary(r)['bounds'],[98,100])
            r['results'][0]['points']=0
            self.assertEqual(studio_run.summary(r)['total'],98)

    def test_numeric_boundary(self):
        q={'answer':0.5,'explanation':'test'}
        for val,ok in [('0.499999',True),('0.500001',True),('0.50000100000001',False),('NaN',False)]:
            self.assertEqual(grade_exam(q,'{"answer":'+val+'}')[0]['ok'],ok)

    def test_new_queue_items_keep_paper(self):
        import studio_server as srv
        import io
        with ExitStack() as stack:
            start=stack.enter_context(patch.object(srv,'start_report_locked',return_value={'id':'fake'}))
            stack.enter_context(patch.object(srv,'CURRENT',{'id':'existing','stop':threading.Event()}))
            stack.enter_context(patch.object(srv,'QUEUE',[]))
            class Post:
                allowed=lambda self:True
                def reply(self,code,data):return code,data
            page=Post();page.path='/api/queue'
            from email.message import Message
            page.headers=Message();page.headers['X-Bench-Action']='1';page.headers['Content-Type']='application/json'
            for suite in ('cs408','math1','invalid'):
                body=json.dumps({'models':['fake'],'suite':suite,'api_key':'offline-test-key'}).encode();page.rfile=io.BytesIO(body)
                page.headers.replace_header('Content-Length',str(len(body))) if 'Content-Length' in page.headers else page.headers.add_header('Content-Length',str(len(body)))
                status,_=srv.Page.do_POST(page)
                self.assertEqual(status,400 if suite=='invalid' else 202)
            self.assertEqual([v.suite for v in srv.QUEUE],['cs408','math1'])
            with patch.object(srv,'run'):
                srv.run_one({},threading.Event(),'offline-test-key');srv.run_one({},threading.Event(),'offline-test-key')
            self.assertEqual([c.args for c in start.call_args_list],[('fake','cs408','offline-test-key','','auto',1),('fake','math1','offline-test-key','','auto',1)])
