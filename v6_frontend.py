"""Interface contracts: derive controls and initial state from a small live data set."""
from copy import deepcopy


def options(kind, label, items, selected, disabled=()):
    return dict(kind=kind, label=label, options=[
        dict(label=name, hint=hint, selected=name in selected, disabled=name in disabled)
        for name, hint in items
    ])


def panel(label, text, opened):
    return dict(kind='detail', label=label, text=text, open=opened)


def pane(heading, *blocks):
    return dict(heading=heading, blocks=list(blocks))


def steps(*items):
    return dict(kind='steps', items=list(items))


def note(text):
    return dict(kind='note', text=text)


def screen(code, title, level, layout, brief, *panes):
    return dict(id=code, group='frontend', title=title, level=level, prompt=(
        f'制作“{title}”，主标题须含此名称。严格按说明的区、块、选项顺序生成界面。'
        '区标题、控件名称和指定文案逐字使用。除明确选中、禁用或展开的项目外，其余均未选中、可操作或折叠。'
        '只放指定的区和块。' + brief
    ), expected=dict(title=title, layout=layout, panes=list(panes)))


SCREENS = [
    screen('F61', '车次改签', '进阶', 'lead',
           '宽屏左宽右窄。左区“可选车次”先写一条常显说明“至少预留20分钟换乘”，再做单选“发车”。'
           '到达时间09:20，旅客2人。按时间排列，标签用发车时间，提示写“余N座”，N 为余座数。'
           '记录[时间,余座]为[10:10,3]、[09:40,2]、[09:35,4]、[09:50,1]。'
           '禁用时间或余座不足的车次，默认最早可用项。右区“换乘步骤”依次列有序步骤“出站”“过天桥”“到北厅”。',
           pane('可选车次', note('至少预留20分钟换乘'),
                options('choice', '发车', [('09:35', '余4座'), ('09:40', '余2座'), ('09:50', '余1座'), ('10:10', '余3座')],
                        ['09:40'], ['09:35', '09:50'])),
           pane('换乘步骤', steps('出站', '过天桥', '到北厅'))),
    screen('F62', '馆藏修订', '高难', 'split',
           '宽屏等宽双列。左区“核验”只放多选组“采纳记录”。按编号升序，用编号作标签、最新版来源作提示，'
           '仅选中最新版通过者，已封存的编号禁用。记录[编号,版次,来源,状态]依次为'
           '[C,2,东馆,通过]、[B,3,西馆,驳回]、[B,1,南馆,通过]、[A,2,北馆,通过]、[C,1,北馆,驳回]、[D,1,南馆,待核]。'
           '封存B、C。右区“异常”只放未通过者的独立折叠块，按编号升序，标题用编号，正文写最新版状态，待核项展开。',
           pane('核验', options('checks', '采纳记录', [('A', '北馆'), ('B', '西馆'), ('C', '东馆'), ('D', '南馆')],
                              ['A', 'C'], ['B', 'C'])),
           pane('异常', panel('B', '驳回', False), panel('D', '待核', True))),
    screen('F63', '预约冲突检查', '高难', 'stack',
           '所有屏幕单列，三个区。“已锁定”按开始时间各写一条常显段落，文案为起止时刻用短横线连接，'
           '现有10:00-10:20和09:10-09:30两段。“加约”只做一组单选“开始时刻”，'
           '候选依次09:30、09:35、09:40、10:20、10:25。每段20分钟，与所有已锁定段必须至少相隔5分钟。'
           '标签用开始时刻，提示写“结束HH:MM”代入结束时刻。禁用冲突项，选中最早合法项。'
           '“确认”只放标题为“校验”的展开折叠块，内容“共N项可选”代入合法项数。',
           pane('已锁定', note('09:10-09:30'), note('10:00-10:20')),
           pane('加约', options('choice', '开始时刻', [('09:30', '结束09:50'), ('09:35', '结束09:55'),
                ('09:40', '结束10:00'), ('10:20', '结束10:40'), ('10:25', '结束10:45')],
                ['09:35'], ['09:30', '09:40', '10:20'])),
           pane('确认', panel('校验', '共2项可选', True))),
    screen('F64', '字幕交付', '高难', 'split',
           '宽屏等宽双列，先“交付语言”后“封装”。第一组为多选“字幕轨”，第二组为单选“容器”，每区先放组再放一条常显说明。'
           '字幕按中、英、法、日排列，提示分别为主轨、复核、待译、复核。主轨强制选中，待译强制不选，二者锁定。'
           '复核轨仅勾选客户要求的项目，客户要求日、法。第一条说明为“实际N轨”，填勾选轨数。'
           '容器按P、Q、R排列，容量分别为3、1、2轨，标题为代号，提示为“上限N轨”。容量不足禁用，'
           '默认选择余量最小的可用容器。第二条说明为“剩余N轨”，填所选容器剩余量。',
           pane('交付语言', options('checks', '字幕轨', [('中', '主轨'), ('英', '复核'), ('法', '待译'), ('日', '复核')],
                                  ['中', '日'], ['中', '法']), note('实际2轨')),
           pane('封装', options('choice', '容器', [('P', '上限3轨'), ('Q', '上限1轨'), ('R', '上限2轨')],
                              ['R'], ['Q']), note('剩余0轨'))),
    screen('F65', '依赖迁移', '极限', 'lead',
           '宽屏左宽右窄，左区“模块”放多选组“本次上线”再放一条常显说明。右区“操作”放有序步骤，随后放独立折叠块。'
           '模块按A到H列出，标签为代号。直接依赖为A无、B依赖A、C依赖A、D依赖BC、E依赖C、F依赖DE、'
           'G依赖B、H依赖FG。提示写直接依赖的连续升序字母串，无依赖填“根”。初选D和G并递归选中所需依赖，'
           '锁定所有被其他选中模块直接或间接依赖的模块。此外E暂不可用，E及依赖它的全部模块禁用。'
           '说明写“已选N项”，填选中总数。步骤每项一个选中模块代号，每次在前置已完成者中取字母最小者。'
           '每个因E不可用而禁用的模块含E自身，按字母序各生成一个折叠块，标题为代号，正文为从E到它沿影响方向的'
           '最短路径（连续字母串，含两端，E自身填E）。只展开路径至少包含两个模块的项。',
           pane('模块', options('checks', '本次上线', [('A', '根'), ('B', 'A'), ('C', 'A'), ('D', 'BC'),
                ('E', 'C'), ('F', 'DE'), ('G', 'B'), ('H', 'FG')], 'ABCDG', 'ABCEFH'), note('已选5项')),
           pane('操作', steps('A', 'B', 'C', 'D', 'G'), panel('E', 'E', False),
                panel('F', 'EF', True), panel('H', 'EFH', True))),
    screen('F66', '开放日选场', '极限', 'stack',
           '三块区域单列。第一块“场次”放多选组“参加”，接一条常显段落“总收益N”。'
           '按代号顺序列A..G，用代号作标签，提示写“起点-终点/收益”（整数，无单位）。数据依次为'
           '[[0,4,6],[0,2,4],[2,5,8],[4,6,6],[5,7,5],[6,9,9],[7,9,4]]。'
           '每场为半开区间。选出总收益最高的至多三场互不重叠活动，并列取代号升序拼接后字典序最小的方案。'
           '默认勾选该方案，把不在任何最优方案中的场次禁用。填入总收益。第二块“备选”仅放独立折叠块，'
           '每个最优方案一个，按编码字典序，标题为方案编码，正文为该方案按开始时间排列的代号以“→”拼接。'
           '仅展开默认方案。第三块“约束”只放有序步骤，依次写“核对冲突”“确认场次”“领取凭证”。',
           pane('场次', options('checks', '参加', [('A', '0-4/6'), ('B', '0-2/4'), ('C', '2-5/8'),
                ('D', '4-6/6'), ('E', '5-7/5'), ('F', '6-9/9'), ('G', '7-9/4')], 'ADF', 'EG'),
                note('总收益21')),
           pane('备选', panel('ADF', 'A→D→F', True), panel('BCF', 'B→C→F', False)),
           pane('约束', steps('核对冲突', '确认场次', '领取凭证'))),
]
CONTRACTS = {task['id']: task['expected'] for task in SCREENS}


def build_tasks(schema):
    return [dict(deepcopy(task), prompt=task['prompt']+schema) for task in SCREENS]


def grade_screen(code, doc):
    """Score the visual hierarchy and the independent properties of each control."""
    ref = CONTRACTS[code]
    panes = doc['panes']
    yield '主标题', ref['title'] in doc['title'], '须含' + ref['title']
    yield '响应式布局', doc['layout'] == ref['layout'], ref['layout']
    headings = [p['heading'] for p in ref['panes']]
    yield '分区与阅读顺序', [p['heading'] for p in panes] == headings, ' → '.join(headings)
    for pane in ref['panes']:
        name = pane['heading']
        candidates = [p['blocks'] for p in panes if p['heading'] == name]
        blocks = candidates[0] if len(candidates) == 1 else []
        kinds = [b['kind'] for b in pane['blocks']]
        yield name+' · 组件顺序', [b['kind'] for b in blocks] == kinds, ' → '.join(kinds)
        for i, target in enumerate(pane['blocks']):
            block = blocks[i] if i < len(blocks) else {}
            label = f'{name} · 第{i+1}项'
            if 'options' not in target:
                yield label, block == target, str(target)
                continue
            control = block.get('kind') == target['kind'] and block.get('label') == target['label']
            yield label+'控件名称与类型', control, target['label']+' / '+target['kind']
            actual, expected = block.get('options', []), target['options']
            labels = [o['label'] for o in expected]
            yield label+'键盘顺序', [o['label'] for o in actual] == labels, ' → '.join(labels)
            for key, title in [('hint', '提示绑定'), ('disabled', '禁用状态'), ('selected', '默认选择')]:
                required = {o['label']: o[key] for o in expected}
                matched = len(actual) == len(labels) and {o['label']: o[key] for o in actual} == required
                yield label+title, matched, str(required)
