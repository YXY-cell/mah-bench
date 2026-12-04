"""Read-only HTTP integration and isolation checks, with synthetic local reports."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler

import studio_server as server
from studio_run import new_report, summary, PLANNED
from studio_frontend import TASKS as FRONT


class ReportRouteTest(TestCase):
    def test_samples_artifacts_and_comparison(self):
        with TemporaryDirectory() as tmp, patch.object(server,'STORE',Path(tmp)):
            def make_report(day):
                r=new_report('model-under-test')
                r.update(started=f'2026-12-0{day}T00:00:00+00:00', ended=f'2026-12-0{day}T00:10:00+00:00', status='完成',protocol='chat')
                r['requests']=[dict(phase='能力',id='F41',ok=True,answer=json.dumps(FRONT[0]['expected']))]
                r['results']=[dict(id=t['id'],group=t['group'],title=t['title'],points=0 if day==2 and t['id']=='F41' else 1, outcome='wrong' if day==2 and t['id']=='F41' else 'full',checks=[]) for t in PLANNED]
                r['summary']=summary(r)
                (Path(tmp)/(r['id']+'.json')).write_text(json.dumps(r),'utf8')
                return r['id']
            a,b=make_report(1),make_report(2)
            with ThreadingHTTPServer(('127.0.0.1',0),server.Page) as http:
                t=Thread(target=http.serve_forever,daemon=True);t.start()
                opener=build_opener(ProxyHandler({}));base=f'http://127.0.0.1:{http.server_port}'
                def get(path):return opener.open(base+path,timeout=3)
                try:
                    for path in ['/api/papers/challenge/sample/'+q['id'] for q in FRONT]+[f'/api/runs/{b}/preview/F41']:
                        with get(path) as res:
                            self.assertIn("default-src 'none'",res.headers['Content-Security-Policy'])
                            self.assertIn('sandbox',res.headers['Content-Security-Policy'])
                            self.assertEqual(res.headers['X-Frame-Options'],'SAMEORIGIN')
                            self.assertIn('<html',res.read().decode().lower())
                    with get(f'/api/runs/{b}/compare?baseline={a}') as res:
                        self.assertIn('F41',json.dumps(json.load(res)))
                    with self.assertRaises(HTTPError) as bad:
                        get(f'/api/runs/{a}/compare?baseline={b}')
                    self.assertEqual(bad.exception.code,400)
                finally:
                    http.shutdown(); t.join()
