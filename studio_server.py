"""Local-only web UI with a single paid run at a time."""
import argparse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
import threading
from urllib.parse import urlsplit, parse_qs
from uuid import uuid4
import webbrowser

from studio_run import (ACTIVE, GROUPS, MAX_CONCURRENCY, ROOT, STORE, new_report,
                        run, save, validate_concurrency)
from regression_compare import compare_runs
from studio_frontend import TASK_BY_ID, preview_front
from studio_exam import EXAMS, questions
from studio_provider import routes, valid_key
from studio_endpoint import PROTOCOLS, route_config
from studio_challenge import VERSION, TASKS
from studio_challenge_tools import TOOLS

ASSETS=ROOT/'studio-web'
PORT=18765
LOCK=threading.Lock()
CURRENT={}
QUEUE=[]
MAX_QUEUE=50
ID=r'[a-f0-9]{32}'
MODEL=r'[A-Za-z0-9][A-Za-z0-9./:_-]{0,127}'


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


@dataclass(slots=True)
class PendingRun:
    qid: str
    model: str
    suite: str
    key: str = field(repr=False)
    base_url: str = ''
    protocol: str = 'auto'
    concurrency: int = 1

    def public(self):
        return dict(qid=self.qid, model=self.model, suite=self.suite, base_url=self.base_url,
                    protocol=self.protocol, concurrency=self.concurrency)


def queue_snapshot_locked():
    return [item.public() for item in QUEUE]


def start_report_locked(model, suite, key, base_url='', protocol='auto', concurrency=1):
    report=new_report(model, suite, base_url, protocol, concurrency)
    stop=threading.Event()
    save(report)
    worker=threading.Thread(target=run_one,args=(report,stop,key),daemon=True)
    worker.start()  # Caller holds LOCK until CURRENT is published.
    CURRENT.update(id=report['id'],model=model,suite=suite,stop=stop,report=report)
    return report


def run_one(report,stop,key):
    try:
        run(report,stop,key)
    finally:
        with LOCK:
            CURRENT.clear()
            if QUEUE:
                nxt=QUEUE.pop(0)
                try:
                    start_report_locked(nxt.model, nxt.suite, nxt.key, nxt.base_url, nxt.protocol, nxt.concurrency)
                except Exception:
                    # A failed handoff leaves no worker to drain pending keys.
                    QUEUE.clear()
                    raise


class Page(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,status,body,ctype='application/json; charset=utf-8',download=False,preview=False):
        if not isinstance(body,bytes):
            body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','SAMEORIGIN' if preview else 'DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"sandbox; default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'" if preview else "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if download:
            self.send_header('Content-Disposition','attachment; filename="myarthub-report.json"')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionResetError,BrokenPipeError,ConnectionAbortedError):
            pass

    def allowed(self):
        return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}

    def do_GET(self):
        if not self.allowed():
            return self.reply(403,{})
        path=urlsplit(self.path).path
        assets={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/catalog.js':('catalog.js','text/javascript'),'/regression.js':('regression.js','text/javascript'),'/app.css':('app.css','text/css')}
        if path in assets:
            filename,ctype=assets[path]
            return self.reply(200,(ASSETS/filename).read_bytes(),ctype+'; charset=utf-8')
        if path=='/api/status':
            return self.reply(200,dict(app='MyArtHub Bench',version=VERSION,manual_key=True,configured=True,
                                       max_concurrency=MAX_CONCURRENCY,
                                       custom_protocols=PROTOCOLS,tasks=len(TASKS)+len(TOOLS),groups=GROUPS,exam_suites=list(EXAMS),
                                       task_catalog=[{k:t[k] for k in ('id','group','title','level','prompt') if k in t}
                                                     for t in TASKS+TOOLS]))
        sample=re.fullmatch('/api/papers/challenge/sample/([^/]+)',path)
        if sample and sample[1] in TASK_BY_ID:
            task=TASK_BY_ID[sample[1]]
            html=preview_front(task['id'],json.dumps(task['expected'],ensure_ascii=False))
            return self.reply(200,html.encode('utf8'),'text/html; charset=utf-8',preview=True)
        if path.startswith('/api/papers/'):
            suite=path.rsplit('/',1)[-1]
            if suite not in EXAMS:
                return self.reply(404,{'error':'未知试卷'})
            return self.reply(200,[{k:q[k] for k in ('id','level','topic','point','question')}
                                   for q in questions(suite)])
        if path=='/api/runs':
            values=[read(p) for p in (STORE/'index').glob('*.json') if re.fullmatch(ID,p.stem)]
            return self.reply(200,sorted(values,key=lambda x:x['started'],reverse=True))
        if path=='/api/queue':
            with LOCK:
                cur={'id':CURRENT['id'],'model':CURRENT.get('model',''),'suite':CURRENT.get('suite','challenge')} if CURRENT else None
                if cur:
                    report=CURRENT.get('report',{})
                    cur.update(base_url=report.get('base_url',''), protocol=report.get('protocol') or report.get('requested_protocol','auto'),
                               concurrency=report.get('concurrency',1))
                items=queue_snapshot_locked()
            return self.reply(200,{'current':cur,'queue':items})
        if path=='/api/archives':
            archives=[]
            for file in sorted((ROOT/'advanced-runs').glob('*/review-report.json'),reverse=True):
                report=read(file)
                for m in report.get('models',[]):
                    if m.get('provider')=='MyArtHub':
                        archives.append({k:m.get(k) for k in ('model','engineering','research','oss','total','tps','status')} |
                                        dict(date=report.get('date'),title=report.get('title')))
            return self.reply(200,archives)
        compare=re.fullmatch('/api/runs/('+ID+')/compare',path)
        if compare:
            query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
            ids=query.get('baseline',[])
            if len(ids)!=1 or not re.fullmatch(ID,ids[0]):
                return self.reply(400,{'error':'请选择有效基线'})
            baseline,current=(STORE/(ident+'.json') for ident in (ids[0],compare[1]))
            if not (baseline.is_file() and current.is_file()):
                return self.reply(404,{'error':'找不到基线或本次记录'})
            try:
                diff=compare_runs(read(baseline),read(current))
            except ValueError as exc:
                return self.reply(400,{'error':str(exc)})
            return self.reply(200,diff)
        preview=re.fullmatch('/api/runs/('+ID+')/preview/([^/]+)',path)
        if preview and preview[2] in TASK_BY_ID:
            record=STORE/(preview[1]+'.json')
            if record.is_file():
                report=read(record)
                for row in report.get('requests',[]):
                    if row.get('phase')=='能力' and row.get('id')==preview[2] and row.get('ok'):
                        html=preview_front(preview[2],row.get('answer') or '')
                        if html:
                            return self.reply(200,html.encode('utf8'),'text/html; charset=utf-8',preview=True)
            return self.reply(404,'<p>本题没有可展示的作品。</p>'.encode('utf8'),'text/html; charset=utf-8',preview=True)
        match=re.fullmatch('/api/runs/('+ID+')(/export)?',path)
        if match:
            f=STORE/(match[1]+'.json')
            if f.is_file():
                if match[2]:
                    return self.reply(200,f.read_bytes(),download=True)
                data=read(f)
                for result in data['results']:
                    if result['id'] in TASK_BY_ID:
                        answer=next((row.get('answer') for row in data['requests'] if row.get('ok') and
                                     row.get('phase')=='能力' and row['id']==result['id']),None)
                        result['preview_available']=bool(answer and preview_front(result['id'],answer))
                for row in data['requests']:
                    row.pop('raw_usage',None)
                    messages=row.pop('messages',[])
                    if row.get('phase') in ('能力','多轮工具') and messages:
                        row['question']=messages[-1].get('content','')
                return self.reply(200,data)
        return self.reply(404,{'error':'未找到记录'})

    def do_POST(self):
        origin=self.headers.get('Origin')
        if (not self.allowed() or self.headers.get('X-Bench-Action')!='1' or
                (origin and origin!='http://'+self.headers['Host'])):
            return self.reply(403,{'error':'仅允许本机评测页面提交'})
        if self.headers.get_content_type()!='application/json':
            return self.reply(415,{})
        try:
            size=int(self.headers.get('Content-Length','0'))
            limit=16384 if self.path=='/api/queue' else 2048
            if not 0<size<=limit:
                raise ValueError()
            args=json.loads(self.rfile.read(size))
            if not isinstance(args,dict):
                raise ValueError()
        except (ValueError,TypeError):
            return self.reply(400,{'error':'表单无效'})
        key=args.pop('api_key',None)
        if self.path in ('/api/runs','/api/queue') and not valid_key(key):
            return self.reply(400,{'error':'请输入有效的 API Key'})
        if self.path in ('/api/runs','/api/queue'):
            try:
                concurrency = validate_concurrency(args.get('concurrency',1))
                base_url, protocol = route_config(args.get('base_url',''), args.get('protocol','auto'), key)
            except ValueError as exc:
                return self.reply(400,{'error':str(exc)})
        suite=args.get('suite','challenge')
        if not isinstance(suite,str) or suite not in ('challenge', *EXAMS):
            return self.reply(400,{'error':'未知试卷'})
        if self.path=='/api/runs':
            model=args.get('model')
            if not isinstance(model,str) or key in model or not re.fullmatch(MODEL,model.strip()):
                return self.reply(400,{'error':'请输入站点提供的完整模型 ID（最多 128 个字符）'})
            try:
                list(routes(model.strip(), key, base_url, protocol))
            except ValueError as exc:
                return self.reply(400,{'error':str(exc)})
            with LOCK:
                if CURRENT:
                    return self.reply(409,{'error':'已有评测进行中','id':CURRENT['id']})
                report=start_report_locked(model.strip(), suite, key, base_url, protocol, concurrency)
            return self.reply(202,{'id':report['id'],'concurrency':concurrency})
        if self.path=='/api/queue':
            raw=args.get('models') if 'models' in args else ([args['model']] if 'model' in args else None)
            if not isinstance(raw,list):
                return self.reply(400,{'error':'请提供模型 ID 列表'})
            cleaned=[]
            for item in raw:
                if not isinstance(item,str):
                    return self.reply(400,{'error':'模型 ID 必须是字符串'})
                name=item.strip()
                if not name:
                    continue
                if key in name or not re.fullmatch(MODEL,name):
                    return self.reply(400,{'error':'模型 ID 格式无效'})
                try:
                    list(routes(name, key, base_url, protocol))
                except ValueError as exc:
                    return self.reply(400,{'error':str(exc)})
                cleaned.append(name)
            if not cleaned:
                return self.reply(400,{'error':'请至少输入一个模型 ID'})
            with LOCK:
                if len(QUEUE)+len(cleaned)>MAX_QUEUE:
                    return self.reply(400,{'error':f'等待队列最多容纳 {MAX_QUEUE} 个模型'})
                started=None
                if not CURRENT:
                    started=start_report_locked(cleaned.pop(0), suite, key, base_url, protocol, concurrency)['id']
                for name in cleaned:
                    QUEUE.append(PendingRun(uuid4().hex, name, suite, key, base_url, protocol, concurrency))
                items=queue_snapshot_locked()
            return self.reply(202,{'started':started,'queued':len(cleaned),'queue':items,'concurrency':concurrency})
        if self.path=='/api/queue/remove':
            qid=args.get('qid')
            if not isinstance(qid,str) or not qid:
                return self.reply(400,{'error':'缺少队列项编号'})
            with LOCK:
                before=len(QUEUE)
                QUEUE[:]=[item for item in QUEUE if item.qid!=qid]
                items=queue_snapshot_locked()
            return self.reply(200,{'ok':True,'removed':before-len(items),'queue':items})
        if self.path=='/api/queue/clear':
            with LOCK:
                QUEUE.clear()
            return self.reply(200,{'ok':True,'queue':[]})
        match=re.fullmatch('/api/runs/('+ID+')/stop',self.path)
        if match:
            with LOCK:
                if CURRENT.get('id')!=match[1]:
                    return self.reply(409,{'error':'该评测已结束'})
                CURRENT['stop'].set()
            return self.reply(200,{'ok':True})
        return self.reply(404,{})


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    url=f'http://127.0.0.1:{PORT}'
    try:
        server=LocalServer(('127.0.0.1',PORT),Page)
    except OSError:
        raise SystemExit(f'无法绑定本地端口 {PORT}，请检查端口是否已被占用。') from None
    STORE.mkdir(exist_ok=True)
    for f in STORE.glob('*.json'):
        if re.fullmatch(ID,f.stem):
            data=read(f)
            if data['status'] in ACTIVE:
                data.update(status='已中断',stage='上次服务退出，已保留当时的记录。')
                save(data)
            elif not (STORE/'index'/f.name).is_file():
                save(data)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    finally:
        # Python waits for executor workers on exit. Do not let them start
        # more paid calls after the local server has been shut down.
        with LOCK:
            QUEUE.clear()
            if CURRENT:
                CURRENT['stop'].set()
        server.server_close()


if __name__=='__main__':
    main()

