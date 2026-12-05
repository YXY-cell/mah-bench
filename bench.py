"""OpenAI-compatible benchmark. Standard library only; no live calls during plan/report."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from getpass import getpass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import random
import re
import time
from urllib import error, request
from urllib.parse import urlsplit

from cases import ALL_CASES, QUICK_IDS


ROOT = Path(__file__).resolve().parent
MAX_REPLY = 8 * 1024 * 1024
SYSTEM = '用中文完成题目并遵守指定格式。材料为虚构测试数据，只根据已给事实作答。'
PERF = '连续写24条简短的中文软件发布前检查事项，每条40至55个汉字，用 01 至 24 编号。直接给清单。'
EXTRA = {'temperature', 'top_p', 'reasoning_effort', 'enable_thinking', 'thinking_budget', 'prompt_cache_options'}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def sha(text):
    return sha256(text.encode('utf-8')).hexdigest()


def value(source, *keys):
    if not isinstance(source, dict):
        return None
    for key in keys:
        if key in source and type(source[key]) is int and source[key] >= 0:
            return source[key]
    return None


def read_usage(raw):
    raw = raw if isinstance(raw, dict) else {}
    prompt_details = raw.get('prompt_tokens_details') or raw.get('input_tokens_details') or {}
    completion_details = raw.get('completion_tokens_details') or raw.get('output_tokens_details') or {}
    cached = value(prompt_details, 'cached_tokens')
    if cached is None:
        cached = value(raw, 'cache_read_input_tokens', 'cachedContentTokenCount', 'total_cached_tokens')
    prompt = value(raw, 'prompt_tokens', 'input_tokens', 'promptTokenCount', 'total_input_tokens')
    if prompt is not None and cached is not None and cached > prompt:
        cached = None
    completion = value(raw, 'completion_tokens', 'output_tokens', 'candidatesTokenCount', 'total_output_tokens')
    reasoning = value(completion_details, 'reasoning_tokens')
    if 'thoughtsTokenCount' in raw:
        reasoning = value(raw, 'thoughtsTokenCount')
        if completion is not None and reasoning is not None:
            completion += reasoning
    return dict(input=prompt, completion=completion, reasoning=reasoning, cached=cached,
                cache_write=value(prompt_details, 'cache_write_tokens', 'cache_creation_input_tokens'))


def estimate_cost(usage, price):
    if not price or usage['input'] is None or usage['completion'] is None:
        return None
    if usage['cached'] is None or usage['cache_write']:
        return None
    uncached = usage['input'] - usage['cached']
    return (uncached*price['input'] + usage['cached']*price['cached_input']
            + usage['completion']*price['output']) / 1_000_000


def stream_response(response, start, sanitize, capture):
    """Measure when nonempty text reaches the caller. Never equate SSE chunks with tokens."""
    pieces, times, chunk_lengths, data = [], [], [], []
    reasoning_at = finish = raw_usage = model = response_id = None
    done = False
    size = 0
    while True:
        if time.perf_counter() - start > capture['timeout']:
            raise TimeoutError('total deadline exceeded')
        line = response.readline(MAX_REPLY + 1)
        if not line:
            break
        size += len(line)
        if size > MAX_REPLY:
            raise ValueError('SSE response exceeded the limit')
        line = line.decode('utf-8').rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].lstrip(' '))
        if line or not data:
            continue
        payload = '\n'.join(data)
        data.clear()
        if payload == '[DONE]':
            done = True
            break
        event = json.loads(payload)
        if event.get('error'):
            raise ValueError('API 返回了流内错误')
        model = event.get('model') or event.get('modelVersion') or model
        response_id = event.get('id') or event.get('responseId') or response_id
        raw_usage = event.get('usage') or event.get('usageMetadata') or raw_usage
        choices = event.get('choices') or []
        if 'candidates' in event:
            choices = []
            for candidate in event['candidates']:
                parts = (candidate.get('content') or {}).get('parts') or []
                reason = candidate.get('finishReason')
                choices.append(dict(index=candidate.get('index', 0), finish_reason=reason.lower() if reason else None,
                                    delta=dict(content=''.join(p.get('text', '') for p in parts if not p.get('thought')),
                                               reasoning_content=''.join(p.get('text', '') for p in parts if p.get('thought')))))
        event_type = event.get('type')
        if event_type == 'response.output_text.delta':
            choices = [{'delta': {'content': event.get('delta')}}]
        elif event_type in {'response.reasoning_summary_text.delta', 'response.reasoning_text.delta'}:
            choices = [{'delta': {'reasoning_content': event.get('delta')}}]
        elif event_type in {'response.created', 'response.completed', 'response.incomplete', 'response.failed'}:
            body = event.get('response') or {}
            raw_usage = body.get('usage') or raw_usage
            model = body.get('model') or model
            response_id = body.get('id') or response_id
            if event_type != 'response.created':
                finish = ('stop' if event_type == 'response.completed' else
                          (body.get('incomplete_details') or {}).get('reason', event_type))
                done = True
                break
        for choice in choices:
            if choice.get('index', 0) != 0:
                continue
            finish = choice.get('finish_reason') or finish
            delta = choice.get('delta') or {}
            current = time.perf_counter() - start
            if delta.get('reasoning_content') or delta.get('reasoning'):
                reasoning_at = current if reasoning_at is None else reasoning_at
            content = delta.get('content')
            if isinstance(content, str) and content:
                pieces.append(content)
                times.append(current)
                chunk_lengths.append(len(content))
    duration = time.perf_counter() - start
    answer = ''.join(pieces)
    # Leading whitespace is retained as output but ignored for the user-visible first-content time.
    visible_indexes = [index for index, part in enumerate(pieces) if part.strip()]
    first = visible_indexes[0] if visible_indexes else None
    span = times[-1] - times[first] if first is not None and len(times) > first + 1 else None
    usage = read_usage(raw_usage)
    capture.update(answer=sanitize(answer), finish=sanitize(str(finish)) if finish else None, done=done,
                   returned_model=sanitize(str(model)) if model else None,
                   response_id=sanitize(str(response_id)) if response_id else None,
                   ttft=times[first] if first is not None else None, reasoning_start=reasoning_at,
                   e2e=duration, usage=usage, raw_usage=raw_usage, chunks=len(times), characters=len(answer),
                   content_chunk_gaps=[b-a for a,b in zip(times, times[1:])],
                   characters_per_s=(sum(chunk_lengths[first+1:]) / span if span and span >= 0.02 else None),
                   endpoint_completion_tps=(usage['completion'] / duration if duration > 0 and usage['completion'] is not None else None),
                   ok=bool(answer.strip()) and finish == 'stop')


def resolve_endpoint(target):
    url = (target.get('base_url') or os.getenv(target.get('base_url_env', 'UNSET_BENCHMARK_URL'), '')).strip().rstrip('/')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(f'{target["name"]} 需要不含凭据或查询参数的 HTTPS Base URL')
    if target.get('protocol') == 'gemini':
        if not re.fullmatch(r'[a-zA-Z0-9.-]+', target['model']):
            raise ValueError('Invalid model ID for Gemini endpoint')
        return f'{url}/models/{target["model"]}:streamGenerateContent?alt=sse'
    suffix = '/responses' if target.get('protocol') == 'responses' else '/chat/completions'
    return url if url.endswith(suffix) else url + suffix


def call(job, target, timeout, open_request=None):
    endpoint, secret = target['endpoint'], target['secret']
    clean = lambda s: s.replace(secret, '[redacted]')
    extras = target.get('params', {})
    if not extras.keys() <= EXTRA:
        raise ValueError('params 含未知字段')
    token_field = target.get('token_field', 'max_tokens')
    if token_field not in {'max_tokens', 'max_completion_tokens'}:
        raise ValueError('token_field 不受支持')
    auth = {'Authorization': f'Bearer {secret}'}
    if target.get('protocol') == 'gemini':
        messages = job.get('messages') or [dict(role='user', content=job['prompt'])]
        contents = [dict(role='model' if m['role'] == 'assistant' else 'user',
                         parts=[dict(text=m['content'])]) for m in messages if m['role'] != 'system']
        generation = {'maxOutputTokens': job['cap']}
        if target.get('gemini_low_thinking', True):
            generation['thinkingConfig'] = {'thinkingLevel': 'low'}
        payload = dict(contents=contents, generationConfig=generation)
        instructions = [dict(text=m['content']) for m in messages if m['role']=='system']
        if instructions:
            payload['systemInstruction'] = {'parts': instructions}
        auth = {'x-goog-api-key': secret}
    elif target.get('protocol') == 'responses':
        payload = dict(model=target['model'], stream=True, max_output_tokens=job['cap'], store=False)
        if 'messages' in job:
            payload['input'] = job['messages']
        else:
            payload.update(instructions=SYSTEM, input=job['prompt'])
        if 'reasoning_effort' in extras:
            payload['reasoning'] = {'effort': extras['reasoning_effort']}
    else:
        messages = job.get('messages')
        if messages is None:
            messages = [dict(role='system', content=SYSTEM), dict(role='user', content=job['prompt'])]
        payload = dict(model=target['model'], messages=messages, stream=True, **extras)
        payload[token_field] = job['cap']
        if target.get('include_usage', True):
            payload['stream_options'] = {'include_usage': True}
    request_body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = request.Request(endpoint, data=request_body, headers=auth | {
                          'Content-Type':'application/json', 'Accept':'text/event-stream'})
    result = {k: v for k,v in job.items() if k not in {'prompt','messages'}}
    result.update(target=target['name'], requested_model=target['model'], timeout=timeout, ok=False,
                  request_sha=sha(request_body.decode('utf-8')), timestamp=datetime.now(timezone.utc).isoformat())
    start = time.perf_counter()
    try:
        opener = open_request or request.build_opener(NoRedirect).open
        with opener(req, timeout=timeout) as response:
            result.update(http=response.status, headers_s=time.perf_counter()-start,
                          request_id=clean(response.headers.get('x-request-id', '')) or None,
                          content_type=response.headers.get_content_type())
            if result['content_type'] != 'text/event-stream':
                result['error'] = 'non_sse_response'
            else:
                stream_response(response, start, clean, result)
                result['estimated_cost'] = estimate_cost(result['usage'], target.get('price_per_million'))
    except error.HTTPError as exc:
        result.update(http=exc.code, error='http_error', retry_after=exc.headers.get('Retry-After'))
        try:
            upstream = json.loads(exc.read(4096)).get('error', {})
            if isinstance(upstream, dict):
                result['error_detail'] = clean(str(upstream.get('message', '')))[:240]
        except (ValueError, OSError, AttributeError):
            pass
        finally:
            exc.close()
    except (TimeoutError, error.URLError, OSError, ValueError) as exc:
        result['error'] = clean(f'{type(exc).__name__}: {exc}')[:300]
    result.setdefault('e2e', time.perf_counter() - start)
    # This sanitizes nested provider-supplied metadata as well as plain error strings.
    encoded_secret = json.dumps(secret, ensure_ascii=False)[1:-1]
    return json.loads(json.dumps(result, ensure_ascii=False).replace(encoded_secret, '[redacted]'))


def jobs(args):
    rng = random.Random(args.seed)
    if args.phase == 'probe':
        return [dict(id='probe', prompt='只回复 OK。', cap=512)]
    if args.phase == 'quality':
        identifiers = QUICK_IDS if args.quick else list(ALL_CASES)
        return [dict(id=identifier, trial=trial, group=ALL_CASES[identifier]['group'],
                     prompt=ALL_CASES[identifier]['prompt'], cap=4096)
                for trial in range(args.repeats) for identifier in rng.sample(list(identifiers), len(identifiers))]
    if args.phase == 'cache':
        samples = []
        for trial in range(args.repeats):
            for length, label in ((85, 'short'), (315, 'long')):
                namespace = f'{rng.getrandbits(80):020x}'
                alternate = f'{rng.getrandbits(80):020x}'

                def prefix(tag):
                    return '\n'.join(f'Corpus {tag} row {i:04d}. Sector {i%13}, channel {i%19}. '
                                     f'Service batch {tag[:8]} uses review policy {i%17} before dispatch.' for i in range(length))

                shared = prefix(namespace)
                for condition, common, challenge in [('cold', shared, '731'), ('warm', shared, '294'),
                                                     ('exact', shared, '294'), ('control', prefix(alternate), '578')]:
                    prompt = f'{common}\n末尾校验码是 {challenge}。只回复这个校验码。'
                    samples.append(dict(id=f'{label}:{trial}:{condition}', condition=condition, size=label,
                                        trial=trial, prompt=prompt, challenge=challenge,
                                        prefix_sha=sha(common), cap=1024))
        return samples
    if args.phase == 'load':
        return [dict(id=f'load:{index}', trial=index, prompt=f'写作样本编号 {rng.getrandbits(50)}。\n{PERF}', cap=2048)
                for index in range(args.concurrency * args.repeats)]
    return [dict(id=f'perf:{index}', trial=index, prompt=f'写作样本编号 {rng.getrandbits(50)}。\n{PERF}', cap=2048)
            for index in range(args.repeats)]


def selected_targets(args):
    targets = json.loads(args.config.read_text(encoding='utf-8-sig'))['targets']
    if args.target:
        targets = [t for t in targets if t['name'] in args.target]
        if {t['name'] for t in targets} != set(args.target):
            raise ValueError('未找到指定目标')
    if not targets or len({t['name'] for t in targets}) != len(targets):
        raise ValueError('目标不能为空且 name 应唯一')
    for target in targets:
        price = target.get('price_per_million')
        if price is not None and (not isinstance(price, dict) or not {'input','cached_input','output'} <= price.keys()
                                  or any(type(price[field]) not in (int,float) or not math.isfinite(price[field])
                                         or price[field] < 0 for field in ('input','cached_input','output'))):
            raise ValueError('单价需包含非负的 input、cached_input 和 output')
    return targets


def run(args, targets, tasks):
    pairs = len(targets) * len(tasks)
    if pairs > args.max_calls:
        raise ValueError(f'计划请求 {pairs} 次，超过 --max-calls {args.max_calls}')
    credentials = {}
    for target in targets:
        if 'REPLACE_' in target['model']:
            raise ValueError(f'请填写 {target["name"]} 的实际模型 ID')
        target['endpoint'] = resolve_endpoint(target)
        name = target['key_env']
        if name not in credentials:
            credentials[name] = os.getenv(name) or getpass(f'{name}（隐藏输入）: ').strip()
        if not credentials[name]:
            raise ValueError(f'{name} 未配置')
        target['secret'] = credentials[name]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    manifest = {t['name']: {k: t.get(k) for k in ('model','params','include_usage','token_field','price_per_million')}
                | {'endpoint_host': urlsplit(t['endpoint']).hostname} for t in targets}
    rng = random.Random(args.seed)
    with args.out.open('x', encoding='utf-8') as output:
        def emit(row):
            output.write(json.dumps(row, ensure_ascii=False) + '\n')
            output.flush()

        emit(dict(type='run', phase=args.phase, seed=args.seed, calls=pairs, concurrency=args.concurrency,
                  bank_sha=sha((ROOT/'cases.py').read_text(encoding='utf-8')), targets=manifest))
        if args.phase == 'load':
            for target in rng.sample(targets, len(targets)):
                with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                    start = time.perf_counter()
                    rows = list(pool.map(lambda job: call(job, target, args.timeout), tasks))
                    elapsed = time.perf_counter() - start
                for row in rows:
                    emit(row)
                good = [row for row in rows if row['ok']]
                token_counts = [row['usage']['completion'] for row in good]
                emit(dict(type='load', target=target['name'], elapsed=elapsed, attempts=len(rows), ok_count=len(good),
                          success_rps=len(good)/elapsed, visible_chars_per_s=sum(row['characters'] for row in good)/elapsed,
                          reported_completion_tps=sum(token_counts)/elapsed if good and None not in token_counts else None))
        else:
            # Cache requests keep intra-model order while alternating which model goes first.
            for job in tasks:
                for target in rng.sample(targets, len(targets)):
                    row = call(job, target, args.timeout)
                    if 'challenge' in row:
                        row['challenge_ok'] = (row.get('answer') or '').strip() == row['challenge']
                    emit(row)
                    print(f'{target["name"]} {job["id"]} {row.get("http", "-")} {row.get("finish") or row.get("error", "-")}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan','run'])
    parser.add_argument('phase', choices=['probe','quality','perf','cache','load'])
    parser.add_argument('--config', type=Path, default=ROOT/'targets.example.json')
    parser.add_argument('--target', action='append')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--concurrency', type=int, default=1)
    parser.add_argument('--seed', type=int, default=1001)
    parser.add_argument('--timeout', type=float, default=90)
    parser.add_argument('--max-calls', type=int, default=120)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 100 or not 1 <= args.concurrency <= 8 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error('无效的重复、并发或超时参数')
    if args.action == 'run' and not args.out:
        parser.error('run 需要 --out')
    targets, tasks = selected_targets(args), jobs(args)
    if args.action == 'plan':
        print(json.dumps(dict(phase=args.phase, per_target=len(tasks), total_calls=len(tasks)*len(targets),
                              max_requested_output_tokens=sum(j['cap'] for j in tasks)*len(targets),
                              largest_prompt_chars=max(len(j['prompt']) for j in tasks)), ensure_ascii=False, indent=2))
    else:
        run(args, targets, tasks)


if __name__ == '__main__':
    main()
