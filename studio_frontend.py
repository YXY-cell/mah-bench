"""Declarative front-end exercises. Scores cover document structure, content and native
control semantics at specified initial states, not screenshot quality or a browser audit.
Previews are complete documents for sandboxed iframe.srcdoc (assign via DOM or escape
at the outer attribute boundary). Control state lasts only for the current document.
"""
from html import escape
import json
from v6_frontend import CONTRACTS, build_tasks, grade_screen


_SCHEMA = '''\n用 JSON 设计可直接渲染的界面，仅交一个对象，不加代码围栏。格式：
{"title":"主标题","layout":"split","panes":[{"heading":"区标题","blocks":[...]}]}。
每个 pane 变成命名的 section。数组顺序即阅读及键盘顺序。窄屏单列；宽屏 layout 取 split（等宽双列）、lead（左宽右窄）或 stack（单列）。
块类型及完整字段如下（只用需要的类型）：
{"kind":"note","text":"段落"}；{"kind":"steps","items":["步骤"]}（有序列表）；
{"kind":"detail","label":"标题","text":"展开内容","open":true}（可独立开合）；
{"kind":"choice"或"checks","label":"组名","options":[{"label":"选项名","hint":"操作提示","selected":false,"disabled":false}]}。
choice 是一组单选，checks 是可独立切换的多选，提示随选中显示。所有标签、提示均为非空纯文本。布尔值用 JSON 布尔量。
最多 4 个区，每区 1–8 个块，每组选项或步骤 1–8 项，每段文本最多 240 字符。不要提交其他字段。评估语义结构、已给事实、响应式布局模式和本地控件状态。'''


def _note(text):
    return dict(kind='note', text=text)


def _detail(label, text, opened):
    return dict(kind='detail', label=label, text=text, open=opened)


def _option(label, hint, selected=False, disabled=False):
    return dict(label=label, hint=hint, selected=selected, disabled=disabled)


def _pane(heading, *blocks):
    return dict(heading=heading, blocks=list(blocks))


def _task(code, title, brief, layout, panes):
    return dict(id=code, group='frontend', title=title, prompt=brief + _SCHEMA,
                expected=dict(title=title, layout=layout, panes=panes))


TASKS = [
    _task('F41', '渡口通行板', '为雨后渡口制作渡口通行板，主标题须含“渡口”。恰好两个区：“航线动态”在前、“改乘指引”在后。'
          '宽屏把更多空间给航线动态。运营简报：芦湾线停航，复航评估在 16:30；石桥线正常，末班 18:10。'
          '航线动态需要两个可独立折叠面板，标题依次为“芦湾线”“石桥线”，内容含对应状态（停航/正常）与时刻。'
          '首屏仅展开有中断的航线。改乘指引用有序步骤：先到北门，再乘 7 路，最后在新港下车。', 'lead', [
              _pane('航线动态', _detail('芦湾线', '停航。16:30 评估复航条件。', True),
                    _detail('石桥线', '正常运行，末班船 18:10 离岸。', False)),
              _pane('改乘指引', dict(kind='steps', items=['从北门出站', '换乘 7 路公交', '在新港下车']))]),
    _task('F42', '档案预约取件', '制作档案预约界面，主标题须含“取件”。宽屏两个等宽区，恰好为“取件时段”“携带材料”，按此顺序。'
          '时段区用一组名为“预约窗口”的单选，按时间列出 09:00、11:00、14:00（选项名即时间）。'
          '服务台记录：09:00 已满；11:00 在东柜；14:00 在西柜。已满项保留但禁选，其他可选，默认最早可预约项。'
          '三个选项各自的提示包含对应的“已满”“东柜”“西柜”。由于禁选项的提示不能被选中查看，时段区另写常显段落说明 09:00 已满。'
          '材料区用常显段落提醒携带证件原件与取件码。', 'split', [
              _pane('取件时段', _note('09:00 已满，请选择其他窗口。'),
                    dict(kind='choice', label='预约窗口', options=[_option('09:00', '已满', disabled=True),
                         _option('11:00', '前往东柜出示材料。', True), _option('14:00', '前往西柜出示材料。')])),
              _pane('携带材料', _note('请备好证件原件和取件码。'))]),
    _task('F43', '器材交接清单', '设计器材交接界面，主标题须含“交接”。交接员依次处理“现场核验”“封箱顺序”两个区，宽窄屏都保持单列。'
          '现场核验要有名为“逐件核对”的独立多选组，标签按台账次序为“机身”“电池”“存储卡”。'
          '交班记录：机身已核对但允许纠正；电池尚未核对；存储卡封存已核对且锁定。'
          '选中时各显示对应凭据提示，须分别提到“序列号”“电量”“封条”。'
          '封箱区展示有序清单：先放防潮包，再合箱盖，最后贴交接签。', 'stack', [
              _pane('现场核验', dict(kind='checks', label='逐件核对', options=[_option('机身', '核对机身序列号。', True),
                  _option('电池', '确认剩余电量。'), _option('存储卡', '确认封条完整。', True, True)])),
              _pane('封箱顺序', dict(kind='steps', items=['放入防潮包', '合上箱盖', '贴上交接签']))]),
]
TASKS.extend(build_tasks(_SCHEMA))
TASK_BY_ID = {t['id']: t for t in TASKS}


def _fields(obj, *names):
    return isinstance(obj, dict) and obj.keys() == set(names)


def _list(x, maximum=8):
    return isinstance(x, list) and 1 <= len(x) <= maximum


def _text(x):
    return (isinstance(x, str) and 0 < len(x) <= 240 and bool(x.strip())
            and all(c >= ' ' and not 0xD800 <= ord(c) <= 0xDFFF for c in x))


def _valid_block(b):
    if not isinstance(b, dict):
        return False
    kind = b.get('kind')
    if kind == 'note':
        return _fields(b, 'kind', 'text') and _text(b['text'])
    if kind == 'steps':
        return _fields(b, 'kind', 'items') and _list(b['items']) and all(map(_text, b['items']))
    if kind == 'detail':
        return (_fields(b, 'kind', 'label', 'text', 'open') and _text(b['label'])
                and _text(b['text']) and type(b['open']) is bool)
    if kind in ('choice', 'checks'):
        return (_fields(b, 'kind', 'label', 'options') and _text(b['label']) and _list(b['options'])
                and all(_fields(o, 'label', 'hint', 'selected', 'disabled') and _text(o['label'])
                        and _text(o['hint']) and type(o['selected']) is bool and type(o['disabled']) is bool
                        for o in b['options'])
                and (kind != 'choice' or sum(o['selected'] for o in b['options']) <= 1))
    return False


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate field')
    return obj


def _parse(text):
    if not isinstance(text, str) or len(text) > 65536:
        return None
    try:
        doc = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None
    if (_fields(doc, 'title', 'layout', 'panes') and _text(doc['title'])
            and doc['layout'] in ('lead', 'split', 'stack') and _list(doc['panes'], 4)
            and all(_fields(p, 'heading', 'blocks') and _text(p['heading']) and _list(p['blocks'])
                    and all(map(_valid_block, p['blocks'])) for p in doc['panes'])):
        return doc
    return None


# Rubrics inspect the authored panes, controls, facts, and initial state. Never consult expected.
_BRIEFS = {'F41': ('渡口', 'lead', '航线动态', '改乘指引'), 'F42': ('取件', 'split', '取件时段', '携带材料'),
           'F43': ('交接', 'stack', '现场核验', '封箱顺序')}


def _blocks(doc, heading, kind):
    return [b for p in doc['panes'] if p['heading'] == heading for b in p['blocks'] if b['kind'] == kind]


def _ordered_steps(blocks, markers):
    return len(blocks) == 1 and len(blocks[0]['items']) == len(markers) and all(
        m in ''.join(s.split()) for m, s in zip(markers, blocks[0]['items']))


def _grade_ferry(doc):
    panels = _blocks(doc, '航线动态', 'detail')
    routes = {b['label']: b for b in panels}
    west, east = routes.get('芦湾线', {}), routes.get('石桥线', {})
    yield '航线控件', [b['label'] for b in panels] == ['芦湾线', '石桥线'], '两个独立 disclosure 按运营顺序排列'
    for name, route, status, time in [('芦湾线', west, '停航', '16:30'), ('石桥线', east, '正常', '18:10')]:
        yield name + '信息', all(s in route.get('text', '') for s in (status, time)), '该航线面板须包含' + status + '及' + time
    yield '首屏状态', west.get('open') is True and east.get('open') is False, '仅中断航线默认展开'
    yield '改乘路径', _ordered_steps(_blocks(doc, '改乘指引', 'steps'), ['北门', '7路', '新港']), '有序列表按北门、7 路、新港排列'


def _grade_controls(code, doc):
    pickup = code == 'F42'
    kind, legend, labels, hints = (('choice', '预约窗口', ['09:00', '11:00', '14:00'], ['已满', '东柜', '西柜']) if pickup
                                   else ('checks', '逐件核对', ['机身', '电池', '存储卡'], ['序列号', '电量', '封条']))
    pane = _BRIEFS[code][2]
    groups = [b for p in doc['panes'] if p['heading'] == pane for b in p['blocks'] if b['kind'] in ('choice', 'checks')]
    group = groups[0] if len(groups) == 1 else {}
    options = group.get('options', [])
    by_label = {o['label']: o for o in options}
    exact = len(options) == len(labels) and set(by_label) == set(labels)
    yield '输入语义', group.get('kind') == kind and group.get('label') == legend, '唯一输入组的类型和可访问名称：' + legend
    yield '选项顺序', [o['label'] for o in options] == labels, '按简报排列全部具名选项'
    selected = {labels[1]} if pickup else {labels[0], labels[2]}
    locked = {labels[0] if pickup else labels[2]}
    for key, target, title in [('selected', selected, '初始选择'), ('disabled', locked, '操作权限')]:
        yield title, exact and {o['label'] for o in options if o[key]} == target, title + '须与记录逐项匹配'
    yield '选项提示', exact and all(h in by_label[k]['hint'] for k, h in zip(labels, hints)), '提示应绑定到对应控件'
    if pickup:
        for heading, markers in [('取件时段', ['09:00', '已满']), ('携带材料', ['证件原件', '取件码'])]:
            copy = ' '.join(b['text'] for b in _blocks(doc, heading, 'note'))
            yield heading + '说明', all(m in copy for m in markers), '常显说明须含' + '、'.join(markers)
    else:
        yield '封箱流程', _ordered_steps(_blocks(doc, '封箱顺序', 'steps'), ['防潮包', '箱盖', '交接签']), '按封箱工序生成有序列表'


def grade_front(task, text):
    """Return deterministic checks for a task mapping (or its ID) and a raw JSON response."""
    code = task.get('id') if isinstance(task, dict) else task
    doc = _parse(text)
    if not isinstance(code, str) or code not in TASK_BY_ID or doc is None:
        return [dict(label='可渲染界面', ok=False, detail='需要已知任务和符合受限组件格式的 JSON 对象')]
    if code in CONTRACTS:
        return [dict(label=name, ok=ok, detail=detail) for name, ok, detail in grade_screen(code, doc)]
    title, layout, first, second = _BRIEFS[code]
    checks = [('页面结构', title in doc['title'] and [p['heading'] for p in doc['panes']] == [first, second],
               '主标题与两个分区的命名和阅读顺序'), ('响应式布局', doc['layout'] == layout, '窄屏单列，宽屏模式：' + layout)]
    checks.extend(_grade_ferry(doc) if code == 'F41' else _grade_controls(code, doc))
    return [dict(label=name, ok=ok, detail=detail) for name, ok, detail in checks]


_CSS = '''*{box-sizing:border-box}body{margin:0;background:#f4f5ef;color:#172d2a;font:1rem/1.6 "Atkinson Hyperlegible Next",system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:68rem;margin:auto;padding:clamp(.75rem,3vw,2.5rem)}h1{font-size:clamp(1.65rem,4vw,2.8rem);line-height:1.2}h2{font-size:1.25rem;margin:0 0 1rem}
.grid{display:grid;gap:1rem;align-items:start}section{min-width:0;background:white;border-top:.25rem solid #226153;padding:1rem}fieldset{min-width:0;margin:.75rem 0;border:1px solid #8b9d97}legend,summary{font-weight:650}summary,label{cursor:pointer;padding:.35rem}label{display:block}label:has(input:disabled){cursor:default}
.hint{display:none;margin-left:1.65rem;color:#354c45}input:checked~.hint{display:block}details{padding:.4rem;border-bottom:1px solid #ccd5cf}summary:focus-visible,input:focus-visible{outline:3px solid #1365af;outline-offset:2px}
@media(min-width:48rem){.split{grid-template-columns:repeat(2,minmax(0,1fr))}.lead{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}}'''


def _render_block(b, ident):
    kind = b['kind']
    if kind == 'steps':
        return '<ol>' + ''.join('<li>' + escape(s) + '</li>' for s in b['items']) + '</ol>'
    if kind == 'note':
        return '<p>' + escape(b['text']) + '</p>'
    if kind == 'detail':
        opened = ' open' if b['open'] else ''
        return f'<details{opened}><summary>{escape(b["label"])}</summary><p>{escape(b["text"])}</p></details>'
    control = 'radio' if kind == 'choice' else 'checkbox'
    parts = ['<fieldset><legend>' + escape(b['label']) + '</legend>']
    for i, o in enumerate(b['options']):
        flags = (' checked' if o['selected'] else '') + (' disabled' if o['disabled'] else '')
        option_id = f'{ident}-{i}'
        parts.append(f'<label><input type="{control}" name="{ident}" aria-labelledby="l{option_id}" '
                     f'aria-describedby="h{option_id}"{flags}> <span id="l{option_id}">{escape(o["label"])}</span>'
                     f'<span class="hint" id="h{option_id}">{escape(o["hint"])}</span></label>')
    return ''.join(parts) + '</fieldset>'


def preview_front(task_id, text):
    """Return an isolated HTML document or None. All model copy enters text nodes only."""
    if not isinstance(task_id, str) or task_id not in TASK_BY_ID:
        return None
    doc = _parse(text)
    if doc is None:
        return None
    title = escape(doc['title'])
    parts = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f'<title>{title}</title><style>{_CSS}</style></head><body><main><h1>{title}</h1>',
             '<div class="grid ' + {'lead':'lead', 'split':'split', 'stack':'stack'}[doc['layout']] + '">']
    for i, pane in enumerate(doc['panes']):
        parts.append(f'<section aria-labelledby="p{i}"><h2 id="p{i}">{escape(pane["heading"])}</h2>')
        parts.extend(_render_block(b, f'g{i}-{j}') for j, b in enumerate(pane['blocks']))
        parts.append('</section>')
    return ''.join(parts) + '</div></main></body></html>'
