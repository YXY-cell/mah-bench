"""Manual-key boundary tests. All credentials and provider responses are synthetic."""
from contextlib import ExitStack
from email.message import Message
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit

import studio_provider as provider
import studio_run as runner
import studio_server as server


class Page:
    allowed=server.Page.allowed

    def __init__(self,path,data=None,headers=None):
        self.path=path
        self.server=type('Local',(),{'server_port':18765})()
        self.headers=Message()
        for name,value in ({'Host':'localhost:18765','Origin':'http://localhost:18765',
                            'X-Bench-Action':'1','Content-Type':'application/json'} | (headers or {})).items():
            self.headers[name]=value
        body=json.dumps(data).encode()
        self.headers['Content-Length']=str(len(body))
        self.rfile=io.BytesIO(body)

    def reply(self,status,data,**kwargs):
        return status,json.dumps(data)


def post(path,body,**headers):
    return server.Page.do_POST(Page(path,body,headers))


class KeyTests(unittest.TestCase):
    first='a._-12345678'
    second='B'*256

    def test_readiness_validation_and_http_guards(self):
        with patch.dict('os.environ',{'MYARTHUB_API_KEY':self.first}), patch('pathlib.Path.home',side_effect=AssertionError):
            status,body=server.Page.do_GET(Page('/api/status'))
            self.assertEqual(status,200)
            self.assertTrue(json.loads(body)['manual_key'] and json.loads(body)['configured'])
            for path in ('/api/queue','/api/runs'):
                for key in (None,'','x'*11,'x'*257,'x'*12+'\n','é'*12,17,{},['fake']):
                    data={'model':'demo'} if key is None else {'model':'demo','api_key':key}
                    self.assertEqual(post(path,data)[0],400)
                status,body=post(path,{'model':'mistake-'+self.first,'api_key':self.first})
                self.assertEqual(status,400)
                self.assertNotIn(self.first,body)
                for headers in ({'Host':'remote:18765'},{'Origin':'http://localhost:18764'},{'X-Bench-Action':''}):
                    self.assertEqual(post(path,{'model':'demo','api_key':self.first},**headers)[0],403)

    def test_private_queue_lifecycle_and_distinct_batch_credentials(self):
        with ExitStack() as stack:
            stack.enter_context(patch.object(server,'CURRENT',{'id':'active'}))
            stack.enter_context(patch.object(server,'QUEUE',[]))
            stack.enter_context(patch.object(server,'run'))
            start=stack.enter_context(patch.object(server,'start_report_locked'))
            def batch(models,key):
                status,body=post('/api/queue',{'models':models,'api_key':key})
                self.assertEqual(status,202)
                self.assertNotIn(self.first,body)
                self.assertNotIn(self.second,body)
                return json.loads(body)['queue']
            batch(['removed','cleared'],self.second)
            qid=server.QUEUE[0].qid
            with self.assertRaises(TypeError):
                json.dumps(server.QUEUE)
            post('/api/queue/remove',{'qid':qid})
            self.assertEqual([item.model for item in server.QUEUE],['cleared'])
            post('/api/queue/clear',{})
            self.assertFalse(server.QUEUE)
            batch(['one','two'],self.first)
            batch(['three'],self.second)
            for _ in range(3):
                server.run_one({},Event(),self.first)
            self.assertEqual([c.args for c in start.call_args_list],[('one','challenge',self.first,'','auto',1),
                             ('two','challenge',self.first,'','auto',1),('three','challenge',self.second,'','auto',1)])
            self.assertFalse(server.QUEUE or server.CURRENT)

    def test_upstream_content_cannot_escape_in_reports_or_errors(self):
        private='opaque-private-diagnostic'
        for response in ('success','error','exception'):
            report=runner.new_report('demo')
            stop=Event()
            def transport(job,target):
                self.assertEqual(target['secret'],self.first)
                if response=='exception':
                    raise ValueError(private+self.first)
                stop.set()
                ok=response=='success'
                return dict(ok=ok,http=200 if ok else 401,answer=self.first if ok else private,
                            raw_usage={self.first:private},returned_model=private,error_detail=private,
                            finish=private,usage={'input':private},error=None if ok else private)
            with TemporaryDirectory() as tmp:
                runner.run(report,stop,self.first,Path(tmp),transport)
                text=json.dumps(report)+''.join(f.read_text('utf8') for f in Path(tmp).rglob('*.json'))
                self.assertNotIn(self.first,text)
                self.assertNotIn(private,text)
                if response=='success':
                    self.assertEqual(report['requests'][0]['answer'],'[redacted]')

    def test_bind_failure_never_opens_an_existing_listener(self):
        with patch('sys.argv',['studio_server.py','--open']), patch.object(server,'LocalServer',side_effect=OSError), \
                patch('urllib.request.urlopen') as probe, patch('webbrowser.open') as browser:
            with self.assertRaisesRegex(SystemExit,str(server.PORT)):
                server.main()
            probe.assert_not_called()
            browser.assert_not_called()

    def test_authenticated_routes_use_fixed_https_origin_and_no_redirect(self):
        job=dict(messages=[{'role':'user','content':'OK'}],id='probe',cap=100)
        protocols=set()
        with patch('urllib.request.build_opener') as build:
            for model in ('claude-test','gemini-test','gpt-test'):
                for target in provider.routes(model,self.first):
                    protocols.add(target['protocol'])
                    endpoint=target['endpoint']
                    self.assertEqual((urlsplit(endpoint).scheme,urlsplit(endpoint).netloc),('https','myarthub.top'))
                    self.assertNotIn(self.first,endpoint)
                    build.reset_mock()
                    build.return_value.open.side_effect=HTTPError(endpoint,302,'redirect',Message(),io.BytesIO(b''))
                    provider.send(job,target)
                    build.assert_called_once()
                    proxy, handler, redirect=build.call_args.args
                    self.assertEqual(proxy.proxies,{})
                    self.assertEqual(type(handler).__name__,'PublicHTTPSHandler')
                    self.assertIs(redirect,provider.NoRedirect)
                    build.return_value.open.assert_called_once()
            self.assertEqual(protocols,{'messages','gemini','responses','chat'})
