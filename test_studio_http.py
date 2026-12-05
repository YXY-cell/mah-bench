"""Exercise the real web entry point without spending a provider credit."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import threading
import unittest
from unittest.mock import patch
from urllib import error,request

import studio_server as server
from studio_run import run,save


class WebTests(unittest.TestCase):
    def test_launch_single_run_stop_persist_export(self):
        ready,release,finished=(threading.Event() for _ in range(3))
        with TemporaryDirectory() as directory, ExitStack() as stack:
            store=Path(directory)
            def transport(job,target):
                ready.set()
                release.wait(5)
                return dict(ok=True,answer='OK',http=200)
            def worker(report,stop,key):
                try:
                    run(report,stop,key,store,transport)
                finally:
                    with server.LOCK:
                        server.CURRENT.clear()
                    finished.set()
            stack.enter_context(patch.object(server,'STORE',store))
            stack.enter_context(patch.object(server,'save',lambda report:save(report,store)))
            stack.enter_context(patch.object(server,'run_one',worker))
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Page)
            stack.callback(http.server_close)
            pool=stack.enter_context(ThreadPoolExecutor(1))
            pool.submit(http.serve_forever)
            stack.callback(http.shutdown)
            stack.callback(release.set)
            base='http://127.0.0.1:'+str(http.server_port)
            opener=request.build_opener(request.ProxyHandler({}))
            def api(path,body=None,action=True):
                headers={'Content-Type':'application/json'}
                if action:
                    headers['X-Bench-Action']='1'
                req=request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
                with opener.open(req,timeout=5) as resp:
                    return json.load(resp)
            with self.assertRaises(error.HTTPError) as blocked:
                api('/api/runs',{'model':'demo','api_key':'local-test-key'},False)
            self.assertEqual(blocked.exception.code,403)
            ident=api('/api/runs',{'model':'demo','api_key':'local-test-key',
                                    'base_url':'https://beidaotoken.cloud/v1beta/','protocol':'gemini'})['id']
            self.assertTrue(ready.wait(3))
            with self.assertRaises(error.HTTPError) as duplicate:
                api('/api/runs',{'model':'demo','api_key':'local-test-key'})
            self.assertEqual(duplicate.exception.code,409)
            path='/api/runs/'+ident
            api(path+'/stop',{})
            release.set()
            self.assertTrue(finished.wait(3))
            self.assertEqual(api('/api/runs')[0]['id'],ident)
            self.assertEqual(api(path)['status'],'已停止')
            exported=api(path+'/export')
            self.assertEqual(len(exported['requests']),1)
            self.assertEqual((exported['base_url'],exported['requested_protocol'],exported['protocol']),
                             ('https://beidaotoken.cloud/v1beta','gemini','gemini'))
            self.assertIsNone(exported['rate'])
            self.assertNotIn('local-test-key',json.dumps(exported))

    def test_queue_runs_models_in_order_and_supports_remove_clear(self):
        order=[]
        gate=threading.Event()
        all_done=threading.Event()
        with TemporaryDirectory() as directory, ExitStack() as stack:
            store=Path(directory)
            def fake_run(report,stop,key):
                order.append(report['model'])
                if report['model']=='m1':
                    gate.wait(5)
                report['status']='完成'
                report['stage']='评测结束'
                save(report,store)
                if report['model']=='m3':
                    all_done.set()
            stack.enter_context(patch.object(server,'STORE',store))
            stack.enter_context(patch.object(server,'save',lambda report:save(report,store)))
            stack.enter_context(patch.object(server,'run',fake_run))
            with server.LOCK:
                server.CURRENT.clear()
                server.QUEUE.clear()
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Page)
            stack.callback(http.server_close)
            pool=stack.enter_context(ThreadPoolExecutor(1))
            pool.submit(http.serve_forever)
            stack.callback(http.shutdown)
            stack.callback(gate.set)
            base='http://127.0.0.1:'+str(http.server_port)
            opener=request.build_opener(request.ProxyHandler({}))
            def api(path,body=None):
                req=request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,
                                    headers={'Content-Type':'application/json','X-Bench-Action':'1'})
                with opener.open(req,timeout=5) as resp:
                    return json.load(resp)
            res=api('/api/queue',{'models':['m1','m2','m3'],'api_key':'local-test-key'})
            self.assertIsNotNone(res['started'])
            self.assertEqual([x['model'] for x in res['queue']],['m2','m3'])
            q=api('/api/queue')
            self.assertEqual(q['current']['model'],'m1')
            m2_qid=q['queue'][0]['qid']
            api('/api/queue/remove',{'qid':m2_qid})
            self.assertEqual([x['model'] for x in api('/api/queue')['queue']],['m3'])
            gate.set()
            self.assertTrue(all_done.wait(5))
            # Wait briefly for finally block to clear CURRENT
            for _ in range(20):
                if api('/api/queue')['current'] is None:
                    break
                threading.Event().wait(0.05)
            self.assertEqual(order,['m1','m3'])
            self.assertIsNone(api('/api/queue')['current'])
            self.assertEqual(api('/api/queue')['queue'],[])


