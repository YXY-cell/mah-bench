"""Score objective answers, export blinded review sheets, and summarize measurements."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from uuid import uuid4

from bench import write_json
from cases import ALL_CASES


ENTRY = '''import json, sys
sys.path.insert(0, '/case')
from solution import solve
result = [solve(item) for item in json.load(sys.stdin)]
print(json.dumps(result, allow_nan=False))
'''


def records(path):
    with path.open(encoding='utf-8') as source:
        return [json.loads(line) for line in source if line.strip()]


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('重复的 JSON 字段')
    return obj


def _number(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError('只允许有限数')
    return value


def extract(answer):
    if not isinstance(answer, str):
        return None
    text = answer.strip()
    wrapped = re.fullmatch(r'```(?:json)?\s*\n([\s\S]*?)\n```', text, re.IGNORECASE)
    try:
        value = json.loads(wrapped[1] if wrapped else text, object_pairs_hook=unique_object,
                           parse_constant=_number, parse_float=_number)
        # Reject escaped lone surrogates before they can enter UTF-8 reports.
        json.dumps(value, ensure_ascii=False).encode('utf8')
        return value
    except (ValueError, RecursionError):
        return None


def equal(expected, actual):
    return (type(expected) is type(actual)
            and json.dumps(expected, sort_keys=True) == json.dumps(actual, sort_keys=True))


def grade_code(case, answer, image):
    raw = extract(answer)
    if not isinstance(raw, dict) or not isinstance(raw.get('source'), str) or len(raw['source']) > 40_000:
        return 0.0, 'invalid_source'
    if image is None:
        return None, 'docker_required'
    name = 'relaybench-' + uuid4().hex
    with TemporaryDirectory(prefix='relaybench-') as directory:
        path = Path(directory)
        for file, content in (('solution.py', raw['source']), ('rules.py', case['helper']), ('entry.py', ENTRY)):
            (path/file).write_text(content, encoding='utf-8')
        command = ['docker','run','--rm','--name',name,'--pull','never','--network','none','--read-only','--log-driver','none',
                   '--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','32','--memory','128m',
                   '--cpus','0.5','--user','65534:65534','--mount',f'type=bind,source={path},destination=/case,readonly',
                   '-i',image,'python','-IB','/case/entry.py']
        inputs = json.dumps([item for item,_ in case['tests']], ensure_ascii=False).encode('utf-8')
        with TemporaryFile() as stdout:
            try:
                result = subprocess.run(command, input=inputs, stdout=stdout, stderr=subprocess.DEVNULL, timeout=20)
            except subprocess.TimeoutExpired:
                subprocess.run(['docker','rm','-f',name], capture_output=True, timeout=10, check=False)
                return 0.0, 'candidate_timeout'
            stdout.seek(0)
            captured = stdout.read(65537)
        if result.returncode in (125, 126, 127):
            return None, 'sandbox_unavailable'
        if result.returncode != 0 or len(captured) > 65536:
            return 0.0, 'candidate_failed'
        parsed = extract(captured.decode('utf-8', errors='replace'))
        if not isinstance(parsed, list) or len(parsed) != len(case['tests']):
            return 0.0, 'invalid_output'
        flags = [equal(expected, item) for (_,expected),item in zip(case['tests'], parsed)]
        return sum(flags)/len(flags), f'{sum(flags)}/{len(flags)}'


def score(args):
    rows = [row for row in records(args.input) if row.get('group')]
    args.out.mkdir(parents=True, exist_ok=False)
    if args.docker_image:
        if not shutil.which('docker') or subprocess.run(['docker','image','inspect',args.docker_image],
                                                         capture_output=True, timeout=10).returncode:
            raise ValueError('Docker 镜像需要提前准备并能在本机运行')
    rng = random.Random(1437)
    rng.shuffle(rows)
    automatic, blind, mapping = [], [], {}
    for index, row in enumerate(rows, 1):
        key = f'R{index:04}'
        case = ALL_CASES[row['id']]
        reference = {field: row[field] for field in ('target','id','trial','group')}
        if not row['ok']:
            automatic.append(dict(ref=key, score=0.0, reason='failed_request', **reference))
        elif case.get('expected'):
            answer = extract(row['answer'])
            expected = case['expected']
            flags = []
            if isinstance(answer, dict):
                for field, expected_value in expected.items():
                    actual = answer.get(field)
                    if case['id'] == 'D10' and isinstance(actual, str) and re.fullmatch(r'\d:\d{2}', actual):
                        # This item specifies the clock times without requiring HH:MM padding.
                        actual = '0' + actual
                    flags.append(equal(expected_value, actual))
            automatic.append(dict(ref=key, score=sum(flags)/len(expected), reason='objective', **reference))
        elif case['group'] == 'engineering':
            result, reason = grade_code(case, row['answer'], args.docker_image)
            automatic.append(dict(ref=key, score=result, reason=reason, **reference))
        else:
            blind.append(dict(ref=key, item=row['id'], prompt=case['prompt'], answer=row['answer'],
                              criteria=case['checks'], marks=[None]*len(case['checks'])))
            mapping[key] = reference
    for filename, collection in (('automatic.json', automatic), ('blind.json', blind), ('private-map.json', mapping)):
        write_json(args.out/filename, collection)


def percentile(items, quantile):
    if not items:
        return None
    ordered = sorted(items)
    return round(ordered[max(0, math.ceil(len(ordered)*quantile)-1)], 4)


def metric(rows, field):
    items = [row[field] for row in rows if type(row.get(field)) in {float,int}]
    return {'n': len(items), 'p50': round(statistics.median(items),4) if items else None,
            'p95': percentile(items,.95)}


def service_report(rows):
    by_group = defaultdict(list)
    for row in rows:
        if not row.get('type'):
            by_group[(row['target'], row.get('size',''), row.get('condition',''))].append(row)
    result = []
    for (target,size,condition), bucket in sorted(by_group.items()):
        valid = [row for row in bucket if row['ok']]
        correct = [row for row in valid if row.get('challenge_ok', True)]
        usage_rows = [row.get('usage') or {} for row in correct]
        known = [usage for usage in usage_rows if usage.get('cached') is not None]
        observed = [usage for usage in known if usage.get('input')]
        tokens = sum(u['input'] for u in observed)
        costs = [r['estimated_cost'] for r in bucket if r.get('estimated_cost') is not None]
        result.append(dict(target=target, size=size, condition=condition, attempted=len(bucket), completed=len(valid),
                           correct_challenge=len(correct) if condition else None,
                           actual_model=dict(Counter(r.get('returned_model') or 'missing' for r in valid)),
                           outcomes=dict(Counter(f'{r.get("http", "-")}/{r.get("finish") or r.get("error")}' for r in bucket)),
                           cache_observed=len(known), cache_hit_requests=sum(u['cached']>0 for u in known),
                           cache_request_hit_rate=(sum(u['cached']>0 for u in known)/len(known) if known else None),
                           cache_token_coverage=(sum(u['cached'] for u in observed)/tokens if tokens else None),
                           estimate_observed=len(costs), estimated_cost_sum=sum(costs) if costs else None,
                           input_tokens=metric([{'v':usage.get('input')} for usage in usage_rows], 'v'),
                           **{name:metric(valid,name) for name in ('ttft','reasoning_start','e2e','characters_per_s','endpoint_completion_tps','chunks')}))
    return result


def quality_report(folder, baseline):
    rows = json.loads((folder/'automatic.json').read_text(encoding='utf-8'))
    mapping = json.loads((folder/'private-map.json').read_text(encoding='utf-8'))
    manual = json.loads((folder/'blind.json').read_text(encoding='utf-8'))
    for item in manual:
        marks = item['marks']
        scored = len(marks) == len(item['criteria']) and all(type(x) is int and x in (0,1) for x in marks)
        rows.append(dict(score=sum(marks)/len(marks) if scored else None, **mapping[item['ref']]))
    collected = defaultdict(list)
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row['target'], row['group'])].append(row)
        if row['score'] is not None:
            collected[(row['target'],row['group'],row['id'],row['trial'])].append(row['score'])
    reports = []
    for (target, group), bucket in sorted(grouped.items()):
        assessed = [row['score'] for row in bucket if row['score'] is not None]
        differences = defaultdict(list)
        for key, values in collected.items():
            name, kind, identifier, trial = key
            if (name,kind) != (target,group) or name == baseline:
                continue
            control = collected.get((baseline,group,identifier,trial))
            if control:
                differences[identifier].append(statistics.mean(values)-statistics.mean(control))
        item_delta = [statistics.mean(values) for values in differences.values()]
        rng = random.Random(88)
        interval = (sorted(statistics.mean(rng.choices(item_delta, k=len(item_delta))) for _ in range(2000))
                    if len(item_delta) >= 5 else [])
        reports.append(dict(target=target, group=group, planned=len(bucket), judged=len(assessed),
                            score_pct=round(100*statistics.mean(assessed),2) if assessed else None,
                            paired_items=len(item_delta),
                            paired_delta_pp=round(100*statistics.mean(item_delta),2) if item_delta else None,
                            paired_ci_pp=[round(100*interval[50],2),round(100*interval[1949],2)] if interval else None))
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    blind = commands.add_parser('score')
    blind.add_argument('input', type=Path)
    blind.add_argument('--out', type=Path, required=True)
    blind.add_argument('--docker-image')
    report = commands.add_parser('report')
    report.add_argument('inputs', type=Path, nargs='+')
    report.add_argument('--review', type=Path)
    report.add_argument('--baseline', default='bailian-flash')
    report.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.action == 'score':
        score(args)
    else:
        data = {}
        for path in args.inputs:
            rows = records(path)
            data[str(path)] = dict(service=service_report(rows), load=[r for r in rows if r.get('type')=='load'])
        if args.review:
            data['quality'] = quality_report(args.review, args.baseline)
        write_json(args.out, data)


if __name__ == '__main__':
    main()
