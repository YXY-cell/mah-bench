"""Pinned relay routes. Credentials are supplied by the current submission."""
from datetime import date
import json
from pathlib import Path
import re
import time
from urllib import error, request

from bench import NoRedirect, call, resolve_endpoint, sha
from studio_endpoint import open_public, route_config

BASE = 'https://myarthub.top'
ROOT = Path(__file__).resolve().parent


def valid_key(key):
    return isinstance(key,str) and re.fullmatch(r'[A-Za-z0-9._-]{12,256}',key) is not None


def routes(model, key, base_url='', protocol='auto'):
    base_url, protocol = route_config(base_url, protocol, key)
    if key in model:
        raise ValueError('模型 ID 无效')
    if base_url:
        target = dict(name='Custom', model=model, secret=key, protocol=protocol, base_url=base_url,
                      gemini_low_thinking=False)
        target['endpoint'] = base_url+'/messages' if protocol=='messages' else resolve_endpoint(target)
        if key in target['endpoint']:
            raise ValueError('接口地址不能包含 API Key')
        yield target
        return
    low = model.lower()
    protocols = (['gemini','chat','responses'] if low.startswith('gemini') and re.fullmatch(r'[A-Za-z0-9.-]+',model)
                 else ['messages','chat','responses'] if low.startswith('claude') else ['responses','chat']
                 if low.startswith(('gpt','o1','o3','o4')) else ['chat','responses'])
    for protocol in protocols:
        target = dict(name='MyArtHub',model=model,secret=key,protocol=protocol,base_url=BASE+'/v1')
        if protocol=='gemini':
            target.update(base_url=BASE+'/gateway/v1beta', gemini_low_thinking=False)
        target['endpoint'] = BASE+'/v1/messages' if protocol=='messages' else resolve_endpoint(target)
        if key in target['endpoint']:
            raise ValueError('URL cannot contain API Key')
        yield target


def anthropic(job, target, timeout):
    key = target['secret']
    msgs=job['messages']
    data=dict(model=target['model'],max_tokens=job['cap'],stream=True,
              system='\n'.join(m['content'] for m in msgs if m['role']=='system'),
              messages=[m for m in msgs if m['role']!='system'])
    body=json.dumps(data,ensure_ascii=False).encode()
    req=request.Request(target['endpoint'],data=body,headers={'Content-Type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'})
    row=dict(ok=False,request_sha=sha(body.decode()),requested_model=target['model'])
    start=time.monotonic()
    answer=[]
    usage={}
    stop=None
    try:
        with open_public(req,timeout=timeout) as resp:
            row['http']=resp.status
            size=0
            while True:
                line=resp.readline(1_000_000)
                size+=len(line)
                if size>8_000_000 or time.monotonic()-start>timeout:
                    raise ValueError('响应超过限制')
                if not line:
                    break
                if not line.startswith(b'data:'):
                    continue
                e=json.loads(line[5:])
                kind=e.get('type')
                if kind=='error':
                    raise ValueError('流内错误')
                if kind=='message_start':
                    msg=e['message']
                    row['returned_model']=msg.get('model')
                    usage.update(msg.get('usage') or {})
                if kind=='content_block_delta' and e['delta'].get('type')=='text_delta':
                    content=e['delta'].get('text','')
                    if content.strip():
                        row.setdefault('ttft',time.monotonic()-start)
                    answer.append(content)
                if kind=='message_delta':
                    stop=e['delta'].get('stop_reason')
                    usage.update(e.get('usage') or {})
                if kind=='message_stop':
                    row['done']=True
                    break
        cached=usage.get('cache_read_input_tokens')
        written=usage.get('cache_creation_input_tokens')
        inp=usage.get('input_tokens')
        row.update(answer=''.join(answer),finish=stop,raw_usage=usage,
                   ok=bool(''.join(answer).strip()) and stop in ('end_turn','stop_sequence') and bool(row.get('done')),
                   usage=dict(input=inp+(cached or 0)+(written or 0) if inp is not None else None,
                              completion=usage.get('output_tokens'),cached=cached,cache_write=written))
    except error.HTTPError as exc:
        row.update(http=exc.code,error='http_error')
        exc.close()
    except (ValueError,OSError):
        row['error']='provider_error'
    row['e2e']=time.monotonic()-start
    out=row.get('usage',{}).get('completion')
    row['endpoint_completion_tps']=out/row['e2e'] if out is not None and row['e2e'] else None
    return row


def send(job,target):
    if target['protocol']=='messages':
        return anthropic(job,target,90)
    return call(job,target,90,open_request=open_public)


def tariff(model):
    entries=json.loads((ROOT/'catalog.json').read_text(encoding='utf8'))['tariffs'].get(model,[])
    eligible=[r for r in entries if r['from']<=date.today().isoformat()]
    return max(eligible,key=lambda r:r['from']) if eligible else None
