"""One durable report per invocation. Incomplete coverage never ranks as a full score."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from secrets import randbits
from statistics import mean, median
from threading import Lock
from types import SimpleNamespace
import json
import math
import os
from uuid import uuid4

from bench import SYSTEM, jobs
from studio_provider import routes, send, tariff, valid_key
from studio_endpoint import route_config
from studio_challenge import GROUPS, TASKS, VERSION, grade
from studio_exam import EXAMS, LEVELS, questions, grade_exam
from general_v3_measure import (TEXT_CAP, TOOL_CAP, TOOL_TURNS, abnormal_checks,
                                ability_profile, diagnostics, measurement, outcome)
from studio_challenge_tools import TOOLS, RULES, CaseSession

ROOT=Path(__file__).resolve().parent
STORE=ROOT/'studio-runs'
TITLES={k:v[0] for k,v in GROUPS.items()}
ACTIVE={'排队中','运行中'}
PERFORMANCE='请按 01 到 16 编号各写一条不同的中文软件发布检查事项，每条 28 至 40 字，直接给清单。'
PLANNED=TASKS+TOOLS
MAX_CONCURRENCY = 8


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def validate_concurrency(value):
    if type(value) is not int or not 1 <= value <= MAX_CONCURRENCY:
        raise ValueError(f'并发题数须为 1 到 {MAX_CONCURRENCY} 的整数')
    return value


def new_report(model, suite='challenge', base_url='', protocol='auto', concurrency=1):
    base_url, protocol = route_config(base_url, protocol)
    config = dict(base_url=base_url, requested_protocol=protocol, protocol=None,
                  concurrency=validate_concurrency(concurrency),
                  rate=None if base_url else tariff(model))
    if suite != 'challenge':
        name, version, _, _ = EXAMS[suite]
        tasks = questions(suite)
        return dict(id=uuid4().hex, version=version, suite=suite, suite_name=name, model=model,
                    started=now(), status='排队中', stage='准备', **config, planned=len(tasks),
                    results=[], requests=[],
                    weights={k:dict(title=k, weight=2*n, planned=n) for k,n in LEVELS.items()})
    return dict(id=uuid4().hex,version=VERSION,model=model,started=now(),status='排队中',stage='准备',
                measurement=measurement(TASKS,TOOLS,RULES,GROUPS),
                **config,planned=len(PLANNED),results=[],requests=[],
                weights={k:dict(title=v[0],weight=v[1],planned=sum(t['group']==k for t in PLANNED))
                         for k,v in GROUPS.items()})


def summary(r):
    groups={}
    lower=upper=0
    for group,g in r['weights'].items():
        known=[v['points'] for v in r['results'] if v['group']==group and v['points'] is not None]
        n=g['planned']
        lower+=sum(known)/n*g['weight']
        upper+=(sum(known)+n-len(known))/n*g['weight']
        groups[group]=dict(**g,graded=len(known),score=round(mean(known)*100,1) if known else None)
    records=r['requests']
    perf=[row for row in records if row['phase']=='测速' and row.get('ok')]
    def p50(field):
        seq=[v[field] for v in perf if v.get(field) is not None]
        return round(median(seq),2) if seq else None
    cache=[row for row in records if row['phase']=='缓存']
    def cache_stats(rows):
        valid=[row for row in rows if row.get('ok') and row['answer'].strip()==row['challenge']]
        known=[row['usage'] for row in valid if row.get('usage',{}).get('cached') is not None]
        counted=[u for u in known if u.get('input')]
        input_tokens=sum(u['input'] for u in counted)
        hits=sum(u['cached']>0 for u in known)
        return dict(attempted=len(rows),correct=len(valid),known=len(known),hits=hits,
                    rate=round(hits/len(known)*100,1) if known else None,
                    coverage=round(100*sum(u['cached'] for u in counted)/input_tokens,1) if input_tokens else None)
    rate=r['rate']
    low=high=0
    priced=0
    if rate:
        for row in records:
            u=row.get('usage') or {}
            inp,out,hit,write=[u.get(k) for k in ('input','completion','cached','cache_write')]
            if inp is None or out is None or (write and rate.get('write') is None):
                continue
            written=write or 0
            if written>inp or (hit or 0)+written>inp:
                continue
            cached_rate=rate.get('cached')
            if cached_rate is None and hit!=0:
                continue
            ordinary=inp-written
            def charge(n):
                return ((ordinary-n)*rate['input']+n*(cached_rate or 0)+written*(rate.get('write') or 0)+out*rate['output'])/1e6
            bounds=[charge(hit)] if hit is not None else [charge(0),charge(ordinary)]
            low+=min(bounds)*rate.get('off_peak_multiplier',1)
            high+=max(bounds)
            priced+=1
    complete=all(g['graded']==g['planned'] for g in groups.values())
    extra={'diagnostics': diagnostics(r), **ability_profile(r)} if 'measurement' in r else {}
    # Rounding a near miss up to 100 would disguise failed checks.
    ceiling = 99.99 if any(row['points'] not in (None, 1) for row in r['results']) else 100
    bounds = [min(round(value, 2), ceiling) for value in (lower, upper)]
    return dict(**extra,groups=groups,total=bounds[0] if complete else None,bounds=bounds,
                graded=sum(g['graded'] for g in groups.values()),tps=p50('endpoint_completion_tps'),
                first=p50('ttft'),speed_n=len(perf),attempted=len(records),ok=sum(bool(x.get('ok')) for x in records),
                cache=cache_stats([row for row in cache if row['condition'] in ('warm','exact')]),
                controls={k:cache_stats([row for row in cache if row['condition']==k]) for k in ('cold','warm','exact','control')},
                price=[low,high] if priced else None,priced=priced)


def save(r,folder=STORE):
    folder.mkdir(exist_ok=True,parents=True)
    dest=folder/(r['id']+'.json')
    temp=dest.with_suffix('.tmp')
    r['summary']=summary(r)
    temp.write_text(json.dumps(r,ensure_ascii=False,allow_nan=False),encoding='utf8')
    os.replace(temp,dest)
    index=folder/'index'
    index.mkdir(exist_ok=True)
    brief={k:v for k,v in r.items() if k not in ('requests','results')}
    short=index/dest.name
    tmp=short.with_suffix('.tmp')
    tmp.write_text(json.dumps(brief,ensure_ascii=False),encoding='utf8')
    os.replace(tmp,short)


def title_error(row):
    return ' · '.join(str(v) for v in (row.get('http'),row.get('error_detail') or row.get('error') or row.get('finish') or '无有效终止标记') if v)


class StopRun(Exception):
    pass


def public_row(raw,key):
    """Keep benchmark output and typed metrics, never upstream diagnostics or headers."""
    row={'ok':raw.get('ok') is True}
    answer=raw.get('answer')
    row['answer']=answer.replace(key,'[redacted]') if row['ok'] and isinstance(answer,str) else ''
    row['answer'] = row['answer'].encode('utf8', errors='replace').decode('utf8')
    if type(raw.get('done')) is bool:
        row['done']=raw['done']
    if type(raw.get('http')) is int and 100<=raw['http']<=599:
        row['http']=raw['http']
    for field in ('headers_s','ttft','e2e','reasoning_start','chunks','characters','characters_per_s','endpoint_completion_tps'):
        value=raw.get(field)
        if type(value) in (int,float) and 0<=value<=1e300 and math.isfinite(value):
            row[field]=value
    usage=raw.get('usage')
    if isinstance(usage,dict):
        row['usage']={k:usage[k] for k in ('input','completion','reasoning','cached','cache_write')
                      if type(usage.get(k)) is int and 0<=usage[k]<=2**53}
    if raw.get('finish') in ('stop','end_turn','stop_sequence','length','max_tokens','max_output_tokens',
                             'malformed_function_call','unexpected_tool_call','tool_calls','function_call','tool_use'):
        row['finish']=raw['finish']
    if raw.get('error'):
        code=raw['error']
        row['error']=code if code in ('non_sse_response','http_error') else 'provider_error'
    # Old chat relays use a 400/422 message to negotiate supported fields.
    # Derive only the recognized field name, never copy a provider message.
    detail=raw.get('error_detail')
    if row.get('http') in (400,422) and isinstance(detail,str):
        for name in ('max_completion_tokens','stream_options','include_usage'):
            if name in detail.lower():
                row['retry_field']=name
                break
    return row


def run(r,stop,key,folder=STORE,transport=send):
    if not valid_key(key) or key in r['model']:
        raise ValueError('请输入有效的模型和 API Key')
    base_url, requested = route_config(r.get('base_url',''), r.get('requested_protocol','auto'), key)
    concurrency = validate_concurrency(r.get('concurrency', 1))
    exam = r.get('suite') in EXAMS
    tasks = questions(r['suite']) if exam else TASKS + TOOLS
    position = {task['id']: i for i, task in enumerate(tasks)}
    report_lock = Lock()
    failure = None
    def persist():
        save(r,folder)
    def check_stop():
        if stop.is_set():
            raise StopRun('已按要求停止')
        if failure:
            raise StopRun(failure)
    def stage(name):
        check_stop()
        r['stage']=name
        persist()
    def ask(phase,target,job):
        nonlocal failure
        msgs=job.get('messages') or [dict(role='system',content=SYSTEM),dict(role='user',content=job['prompt'])]
        with report_lock:
            check_stop()
        try:
            row=public_row(transport(dict(job,messages=msgs),target),key)
        except Exception:
            # An isolated provider failure is missing evidence, not a wrong
            # answer. Do not persist exception text that may contain a key.
            row=dict(ok=False,answer='',error='provider_error')
        row.update(id=job['id'],phase=phase,protocol=target['protocol'],messages=msgs,cap=job['cap'])
        for field in ('condition','challenge','size'):
            if field in job:
                row[field]=job[field]
        with report_lock:
            r['requests'].append(row)
            if row.get('http') in (401,402,403,429):
                failure = failure or '接口拒绝或限流，已停止后续请求。'+title_error(row)
            elif phase!='连接' and len(r['requests'])>=3 and all(not x.get('ok') and
                    (x.get('error') or x.get('http',0)>=500) for x in r['requests'][-3:]):
                failure = failure or '连续三次请求失败。'+title_error(row)
            persist()
            if failure and not row['ok']:
                raise StopRun(failure)
        return row
    def finish_task(task,checks,issue=None,finish=None):
        pts=mean(x['ok'] for x in checks) if checks else None
        info={'outcome':outcome(pts,finish)} if 'measurement' in r else {}
        result = dict(**info,id=task['id'],group=task['group'],title=task['title'],points=pts,
                      level=task.get('level'),checks=checks,issue=issue)
        with report_lock:
            r['results'].append(result)
            if concurrency > 1:
                r['results'].sort(key=lambda item: position[item['id']])
                r['stage'] = f"并发 {concurrency} · 已处理 {len(r['results'])}/{len(tasks)} 题"
            persist()

    def assess(task):
        if task['group'] != 'tools':
            row = ask('能力', target, dict(id=task['id'], prompt=task['prompt'], cap=8192 if exam else TEXT_CAP))
            if not row['ok']:
                if exam:
                    checks = []
                    if row.get('finish') in ('length','max_tokens','max_output_tokens'):
                        checks.append(dict(label='在输出上限内完成',ok=False,detail='模型输出已截断'))
                    return checks, title_error(row), row.get('finish')
                return abnormal_checks(row), title_error(row), row.get('finish')
            grader = grade_exam if exam else grade
            try:
                return grader(task, row['answer']), None, row.get('finish')
            except Exception:
                return [], '判题异常，未计分', None

        msgs = [dict(role='system', content=SYSTEM), dict(role='user', content=task['prompt'] + RULES)]
        session = CaseSession(task)
        for turn in range(1, TOOL_TURNS+1):
            row = ask('多轮工具', target, dict(id=f"{task['id']}-{turn}", messages=msgs.copy(), cap=TOOL_CAP))
            if not row['ok']:
                return abnormal_checks(row), title_error(row), row.get('finish')
            try:
                response = session.apply(row['answer'])
                if session.answer is not None or turn == TOOL_TURNS:
                    return session.checks(), None, row.get('finish')
                msgs.extend([dict(role='assistant', content=row['answer']),
                             dict(role='user', content='工具结果 '+json.dumps(response, ensure_ascii=False))])
            except Exception:
                return [], '工具判题异常，未计分', None

    def worker():
        nonlocal failure
        try:
            while True:
                with report_lock:
                    check_stop()
                    task = next(pending, None)
                    if task is None:
                        return
                    if concurrency == 1:
                        stage(task['id']+' · '+task['title'] if exam else task['title'])
                finish_task(task, *assess(task))
        except StopRun:
            # In-flight requests in other workers can still finish and be recorded.
            return
        except Exception:
            with report_lock:
                failure = failure or '运行异常，评测已停止。'
            raise

    try:
        r['status']='运行中'
        stage('检查模型接口')
        target=None
        for candidate in routes(r['model'],key,base_url,requested):
            row=ask('连接',candidate,dict(id='probe',prompt='请只回复 OK。',cap=1024))
            if candidate['protocol']=='chat':
                for _ in range(2):
                    if row.get('http') not in (400,422):
                        break
                    detail=row.get('retry_field') or ''
                    if 'max_completion_tokens' in detail and candidate.get('token_field')!='max_completion_tokens':
                        candidate['token_field']='max_completion_tokens'
                    elif ('stream_options' in detail or 'include_usage' in detail) and candidate.get('include_usage',True):
                        candidate['include_usage']=False
                    else:
                        break
                    row=ask('连接',candidate,dict(id='probe',prompt='请只回复 OK。',cap=1024))
            if row.get('ok'):
                target=candidate
                break
            if row.get('http') not in (400,404,405,415,422,501) and row.get('error')!='non_sse_response':
                break
        if not target:
            raise StopRun('模型连接失败。'+title_error(row))
        r.update(protocol=target['protocol'], base_url=target['base_url'])
        pending = iter(tasks)
        if concurrency == 1:
            worker()
        else:
            stage(f'并发 {concurrency} · 已处理 0/{len(tasks)} 题')
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                workers = [pool.submit(worker) for _ in range(concurrency)]
                for future in workers:
                    future.result()
        check_stop()
        if exam:
            r.update(status='完成',stage='评测结束')
            return
        for i in range(3):
            stage(f'串行测速 {i+1}/3')
            ask('测速',target,dict(id=f'speed-{i+1}',prompt=f'写作样本 {i+1}。'+PERFORMANCE,cap=4096))
        cache_jobs=jobs(SimpleNamespace(seed=randbits(48),phase='cache',repeats=1))
        for i,job in enumerate(cache_jobs,1):
            stage(f'缓存对照 {i}/{len(cache_jobs)}')
            ask('缓存',target,job)
        check_stop()
        r['status']='完成'
        r['stage']='评测结束'
    except StopRun as exc:
        r.update(status='已停止' if stop.is_set() else '未完成',stage=str(exc))
    except Exception:
        r.update(status='未完成',stage='运行异常，评测已停止。')
    finally:
        r['ended']=now()
        persist()

