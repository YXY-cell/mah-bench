"""Measurement contract for the general challenge form."""
import hashlib
import json

TEXT_CAP = 8192
TOOL_CAP = 4096
TOOL_TURNS = 10
TRUNCATED = {'length', 'max_tokens', 'max_output_tokens'}
INVALID_FINISH = {'malformed_function_call', 'unexpected_tool_call', 'tool_calls', 'function_call'}


def measurement(tasks, tools, rules, weights):
    ids = [t['id'] for t in tasks + tools]
    if len(set(ids)) != len(ids) or set(weights) != {t['group'] for t in tasks + tools} or sum(w for _,w in weights.values()) != 100:
        raise ValueError('通用试卷题号或权重错误')
    config = dict(text_cap=TEXT_CAP, tool_cap=TOOL_CAP, tool_turns=TOOL_TURNS, task_ids=ids)
    # Include hidden expected fields, tool state, SQL generator and grader source in the fingerprint.
    from pathlib import Path
    root = Path(__file__).resolve().parent
    from bench import SYSTEM
    dependencies = ('studio_challenge_sql.py', 'studio_challenge_advanced.py', 'studio_challenge.py',
                    'studio_challenge_tools.py', 'studio_frontend.py', 'v4_bank.py', 'v5_bank.py', 'v5_policy.py', 'v5_sql.py',
                    'general_v3_measure.py', 'score.py', 'studio_run.py')
    sources = [root.joinpath(name).read_text(encoding='utf8') for name in dependencies]
    snapshot = json.dumps([tasks, tools, rules, SYSTEM, weights, config, sources], sort_keys=True,
                          ensure_ascii=False, separators=(',', ':'))
    config['form_sha256'] = hashlib.sha256(snapshot.encode()).hexdigest()
    return config


def abnormal_checks(row):
    if row.get('error') or row.get('http', 200) != 200:
        return []
    reason = row.get('finish')
    if row.get('protocol') == 'messages' and not row.get('done'):
        return []
    if reason == 'tool_use':
        reason = 'tool_calls'
    if reason in TRUNCATED:
        return [dict(label='在输出预算内交付', ok=False, detail='接口返回截断标记 '+reason)]
    if reason in INVALID_FINISH or (reason in {'stop','end_turn','stop_sequence'} and not str(row.get('answer') or '').strip()):
        return [dict(label='交付可判答案', ok=False, detail='接口报告终止，但没有交付要求的答案：'+reason)]
    return []


def outcome(points, finish=None):
    if points is None:
        return 'missing'
    if finish in TRUNCATED:
        return 'truncated'
    if points == 1:
        return 'full'
    return 'partial' if points else 'wrong'


def diagnostics(report):
    completed = {t['id']:t['outcome'] for t in report['results']}
    attempted = {row['id'].split('-')[0] for row in report['requests'] if row['phase'] in ('多轮工具','能力')}
    counts = dict.fromkeys(('full','partial','wrong','truncated','missing','unattempted'),0)
    for task_id in report['measurement']['task_ids']:
        label = completed.get(task_id, 'missing' if task_id in attempted else 'unattempted')
        counts[label] += 1
    return counts
