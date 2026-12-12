"""Read-only comparison of two saved general challenge reports. No provider or live form dependency."""
from collections import Counter
from datetime import datetime
from math import isfinite
import re


def _instant(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.utcoffset() is None:
            raise ValueError
        return stamp
    except (AttributeError, ValueError, TypeError):
        raise ValueError('记录缺少带时区的开始时间') from None


def _conditions(run):
    if not isinstance(run, dict) or run.get('suite', 'challenge') != 'challenge' or run.get('status') != '完成':
        raise ValueError('仅支持已完成的通用挑战记录')
    if not isinstance(run.get('id'), str) or not run['id'].strip():
        raise ValueError('运行 ID 缺失')
    measure = run.get('measurement')
    sha = measure.get('form_sha256') if isinstance(measure, dict) else None
    if not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{64}', sha):
        raise ValueError('记录缺少题本 SHA-256')
    values = {key: run.get(key) for key in ('model', 'protocol', 'version')}
    if not all(isinstance(v, str) and v.strip() for v in values.values()):
        raise ValueError('记录缺少请求模型、协议或版本')
    concurrency = run.get('concurrency', 1)
    if type(concurrency) is not int or concurrency < 1:
        raise ValueError('并发题数无效')
    return dict(**values, base_url=run.get('base_url') or '', form_sha256=sha, concurrency=concurrency)


def _index(run):
    ids = run['measurement'].get('task_ids')
    if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids)
            or len(set(ids)) != len(ids) or run.get('planned') != len(ids)):
        raise ValueError('记录中的计划题号不完整')
    groups = run.get('weights')
    if not isinstance(groups, dict) or not groups:
        raise ValueError('维度权重缺失')
    for key, g in groups.items():
        if (not isinstance(key, str) or not isinstance(g, dict) or type(g.get('planned')) is not int
                or g['planned'] <= 0 or type(g.get('weight')) not in (float, int)
                or not 0 <= g['weight'] <= 100):
            raise ValueError('维度权重或计划数量无效')
    if sum(g['weight'] for g in groups.values()) != 100 or sum(g['planned'] for g in groups.values()) != len(ids):
        raise ValueError('维度权重或计划数量不完整')
    rows = {}
    if not isinstance(run.get('results'), list):
        raise ValueError('缺少逐题记录')
    for row in run['results']:
        if not isinstance(row, dict) or row.get('id') not in ids or row['id'] in rows:
            raise ValueError('结果包含未知或重复题号')
        if not isinstance(row.get('group'), str) or row['group'] not in groups:
            raise ValueError('未知题目维度')
        p = row.get('points')
        if p is not None and (type(p) not in (float, int) or not isfinite(p) or not 0 <= p <= 1):
            raise ValueError('无效的题目分数')
        rows[row['id']] = row
    return ids, groups, rows


def _score(row):
    points = row.get('points')
    return None if points is None else round(points * 100, 6)


def _outcome(row):
    if not row:
        return 'unattempted'
    p = row.get('points')
    return row.get('outcome') or ('missing' if p is None else 'full' if p == 1 else 'wrong' if p == 0 else 'partial')


def compare_runs(baseline, current):
    """Return JSON-ready percentage point deltas (current minus baseline), or raise ValueError."""
    conditions = _conditions(baseline)
    if _conditions(current) != conditions:
        raise ValueError('API 地址、请求模型、协议、并发题数、版本和题本 SHA-256 必须一致')
    if baseline['id'] == current['id'] or _instant(baseline.get('started')) >= _instant(current.get('started')):
        raise ValueError('基线必须是开始时间更早的另一条记录')
    ids, weights, before = _index(baseline)
    new_ids, new_weights, after = _index(current)
    if ids != new_ids or weights != new_weights:
        raise ValueError('保存的题号或维度定义不一致')
    tasks = []
    counts = Counter()
    for tid in ids:
        a, b = before.get(tid, {}), after.get(tid, {})
        if a and b and a['group'] != b['group']:
            raise ValueError('同题的维度不一致')
        group = (b or a).get('group')
        counts[group] += 1
        av, bv = _score(a), _score(b)
        delta = None if av is None or bv is None else round(bv - av, 6)
        tasks.append(dict(id=tid, title=(b or a).get('title', tid), group=group,
                          baseline=av, current=bv, baseline_outcome=_outcome(a), current_outcome=_outcome(b), delta=delta))
    dimensions = []
    totals = [0., 0.]
    coverage = [0, 0]
    for group, definition in weights.items():
        planned = definition['planned']
        if counts[group] > planned:
            raise ValueError('维度题数超过计划')
        rows = [t for t in tasks if t['group'] == group]
        paired = [t['delta'] for t in rows if t['delta'] is not None]
        dim = dict(group=group, title=definition.get('title', group), weight=definition['weight'], planned=planned,
                   paired=len(paired), delta=round(sum(paired)/len(paired), 4) if paired else None)
        for idx, (key, indexed) in enumerate((('baseline', before), ('current', after))):
            points = [r['points'] for r in indexed.values() if r['group'] == group and r.get('points') is not None]
            coverage[idx] += len(points)
            dim[key + '_graded'] = len(points)
            totals[idx] += sum(points)/planned*definition['weight']
        dimensions.append(dim)
    # Historical forms published one decimal. Match the precision of the archived run.
    scores = []
    for run, total, graded in zip((baseline, current), totals, coverage):
        if graded < len(ids):
            scores.append(None)
            continue
        current_scale = 'task_levels' in run['measurement']
        score = round(total, 2 if current_scale else 1)
        if current_scale and any(row['points'] != 1 for row in run['results']):
            score = min(score, 99.99)
        scores.append(score)
    total_delta = round(scores[1] - scores[0], 2) if None not in scores else None
    return dict(baseline_id=baseline['id'], current_id=current['id'], conditions=conditions, planned=len(ids),
                baseline_graded=coverage[0], current_graded=coverage[1], baseline_total=scores[0],
                current_total=scores[1], total_delta=total_delta, dimensions=dimensions, tasks=tasks)
