"""Offline, versioned graduate-exam banks. Only the prompt is sent to the model."""
from collections import Counter
from functools import lru_cache
import json
from decimal import Decimal, InvalidOperation
import math
from pathlib import Path
import re

EXAMS = {
    'cs408': ('考研 408', '408-1.0', 'exam408.json', 'C'),
    'math1': ('考研数学一', 'MATH1-1.0', 'exammath.json', 'M'),
}
LEVELS = {'简单': 10, '中难': 20, '高难': 20}
RULE = '\n只提交 JSON 对象 {"answer":数值或数值数组}；按题目顺序作答。非整数请保留至少六位小数或给出更精确值，不提交单位。'


@lru_cache(maxsize=None)
def questions(suite):
    _, _, filename, prefix = EXAMS[suite]
    rows = json.loads(Path(__file__).with_name(filename).read_text(encoding='utf-8-sig'))
    if Counter(q['level'] for q in rows) != LEVELS or [q['id'] for q in rows] != [f'{prefix}{i:02}' for i in range(1, 51)]:
        raise ValueError(f'{suite} 题量、难度或编号错误')
    tasks = []
    for q in rows:
        a = q['answer'] if isinstance(q['answer'], list) else [q['answer']]
        if not a or not all(type(x) in (int, float) and math.isfinite(x) for x in a):
            raise ValueError(f"{q['id']}: 参考答案无效")
        tasks.append(dict(q, group=q['level'], title=f"{q['level']} · {q['topic']} · {q['point']}", prompt=q['question'] + RULE))
    return tuple(tasks)


def grade_exam(task, text):
    raw = text.strip() if isinstance(text, str) else ''
    fence = re.fullmatch(r'```(?:json)?\s*(.*?)\s*```', raw, re.S | re.I)
    try:
        obj = json.loads(fence[1] if fence else raw, parse_float=Decimal)
    except (ValueError, InvalidOperation, RecursionError):
        obj = None
    val = obj.get('answer') if isinstance(obj, dict) else None
    ref = task['answer']
    def equal(x, y):
        if type(x) not in (int, Decimal):
            return False
        if type(y) is int:
            return x == y
        ref_decimal = Decimal(str(y))
        return ref_decimal - Decimal('0.000001') <= x <= ref_decimal + Decimal('0.000001')
    if isinstance(ref, list):
        passed = isinstance(val, list) and len(ref) == len(val) and all(equal(x,y) for x,y in zip(val,ref))
    else:
        passed = equal(val, ref)
    return [dict(label='最终答案', ok=passed, detail=f"参考：{ref}。{task['explanation']}")]
