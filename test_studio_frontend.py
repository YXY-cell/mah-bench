"""Self-test: python -m unittest -v test_studio_frontend"""
import copy
from itertools import combinations
from html.parser import HTMLParser
import json
import unittest

from studio_frontend import TASKS, TASK_BY_ID, grade_front, preview_front


def answer(code):
    return copy.deepcopy(TASK_BY_ID[code]['expected'])


def failures(code, doc):
    checks = grade_front({'id': code, 'expected': {}}, json.dumps(doc))
    return {check['label'] for check in checks if not check['ok']}


class Markup(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.nodes = []
        self.text = []
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.nodes.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)

    def attrs(self, tag):
        return [attrs for name, attrs in self.nodes if name == tag]


class FrontendTests(unittest.TestCase):
    def test_references_and_alternative_copy(self):
        self.assertEqual([task['id'] for task in TASKS], ['F41', 'F42', 'F43', 'F61', 'F62', 'F63', 'F64', 'F65', 'F66'])
        for task in TASKS:
            with self.subTest(code=task['id']):
                doc = answer(task['id'])
                doc['title'] = '今日服务 · ' + doc['title']
                checks = grade_front(dict(task, expected={}), json.dumps(doc))
                self.assertGreaterEqual(len(checks), 6)
                self.assertTrue(all(c['ok'] is True and set(c) == {'label', 'ok', 'detail'} for c in checks), checks)
                html = preview_front(task['id'], json.dumps(doc))
                self.assertTrue(html.startswith('<!doctype html>'))
                markup = Markup(html)
                self.assertIn(doc['title'], markup.text)
                self.assertEqual(len(markup.attrs('section')), len(doc['panes']))
                self.assertEqual(len(markup.attrs('h1')), 1)
                self.assertIn('@media(min-width:48rem)', html)

    def test_controls_and_domain_logic(self):
        for code in ('F61', 'F62', 'F63', 'F64', 'F65', 'F66'):
            doc = answer(code)
            control = next(b for p in doc['panes'] for b in p['blocks'] if 'options' in b)
            control['options'][0]['disabled'] ^= True
            self.assertEqual(len(failures(code, doc)), 1)
            control['options'][0]['hint'] = '未知'
            self.assertEqual(len(failures(code, doc)), 2)
            doc['panes'].reverse()
            self.assertIn('分区与阅读顺序', failures(code, doc))
        dependencies = dict(A='', B='A', C='A', D='BC', E='C', F='DE', G='B', H='FG')
        selected, blocked = set('DG'), {'E'}
        for _ in range(len(dependencies)):
            required = {parent for item in selected for parent in dependencies[item]}
            selected |= required
            blocked |= {item for item, parents in dependencies.items() if blocked.intersection(parents)}
        options = answer('F65')['panes'][0]['blocks'][0]['options']
        self.assertEqual({o['label'] for o in options if o['selected']}, selected)
        self.assertEqual({o['label'] for o in options if o['disabled']}, required | blocked)

    def test_all_optimal_itineraries(self):
        slots = [(0,4,6), (0,2,4), (2,5,8), (4,6,6), (5,7,5), (6,9,9), (7,9,4)]
        plans = {}
        for n in (1, 2, 3):
            for indices in combinations(range(len(slots)), n):
                if all(slots[i][1] <= slots[j][0] for i, j in combinations(indices, 2)):
                    plans[''.join('ABCDEFG'[i] for i in indices)] = sum(slots[i][2] for i in indices)
        best = max(plans.values())
        winners = sorted(p for p, v in plans.items() if v == best)
        choice, panels, _ = answer('F66')['panes']
        options = choice['blocks'][0]['options']
        self.assertEqual(choice['blocks'][1]['text'], f'总收益{best}')
        self.assertEqual([p['label'] for p in panels['blocks']], winners)
        self.assertEqual(''.join(o['label'] for o in options if o['selected']), winners[0])
        self.assertEqual({o['label'] for o in options if not o['disabled']}, set(''.join(winners)))

    def test_ferry_wrong_but_renderable(self):
        doc = answer('F41')
        blockers, path = doc['panes']
        blockers['blocks'][1]['text'] = '正常，末班 16:30'
        blockers['blocks'][1]['open'] = True
        path['blocks'][0]['items'].reverse()
        self.assertEqual(failures('F41', doc), {'石桥线信息', '首屏状态', '改乘路径'})
        self.assertEqual(len(Markup(preview_front('F41', json.dumps(doc))).attrs('details')), 2)

    def test_pickup_partial_credit(self):
        doc = answer('F42')
        options = doc['panes'][0]['blocks'][1]['options']
        options[0]['selected'], options[1]['selected'] = True, False
        options[0]['disabled'] = False
        options[1]['hint'], options[2]['hint'] = options[2]['hint'], options[1]['hint']
        self.assertEqual(failures('F42', doc), {'初始选择', '操作权限', '选项提示'})
        doc['panes'][0]['blocks'][0]['kind'] = 'detail'
        doc['panes'][0]['blocks'][0].update(label='时段说明', open=False)
        self.assertIn('取件时段说明', failures('F42', doc))

    def test_handoff_partial_credit(self):
        doc = answer('F43')
        doc['layout'] = 'lead'
        group = doc['panes'][0]['blocks'][0]
        group['kind'] = 'choice'
        group['options'][2]['selected'] = False
        doc['panes'][1]['blocks'][0] = {'kind': 'note', 'text': '先放防潮包，再合箱盖，最后贴交接签'}
        self.assertEqual(failures('F43', doc), {'响应式布局', '输入语义', '初始选择', '封箱流程'})

    def test_rendered_semantics_and_initial_states(self):
        for code, kind, selected, locked in [('F42', 'radio', [1], [0]), ('F43', 'checkbox', [0, 2], [2])]:
            markup = Markup(preview_front(code, json.dumps(answer(code))))
            controls = markup.attrs('input')
            self.assertEqual(len(controls), 3)
            self.assertEqual({c['type'] for c in controls}, {kind})
            self.assertEqual(len({c['name'] for c in controls}), 1)
            self.assertEqual([i for i,c in enumerate(controls) if 'checked' in c], selected)
            self.assertEqual([i for i,c in enumerate(controls) if 'disabled' in c], locked)
            names = [a['id'] for _, a in markup.nodes if 'id' in a]
            self.assertEqual(len(names), len(set(names)))
            for c in controls:
                self.assertIn(c['aria-labelledby'], names)
                self.assertIn(c['aria-describedby'], names)
            self.assertEqual(len(markup.attrs('legend')), 1)
        ferry = Markup(preview_front('F41', json.dumps(answer('F41'))))
        self.assertEqual(['open' in a for a in ferry.attrs('details')], [True, False])

    def test_untrusted_copy_remains_text(self):
        payload = '</title></style><img src="https://invalid.example/" onerror="bad()"> & \' '
        doc = answer('F42')
        doc['title'] = doc['panes'][0]['heading'] = doc['panes'][0]['blocks'][0]['text'] = payload
        group = doc['panes'][0]['blocks'][1]
        group['label'] = group['options'][0]['label'] = group['options'][0]['hint'] = payload
        html = preview_front('F42', json.dumps(doc))
        markup = Markup(html)
        self.assertIn(payload, markup.text)
        self.assertFalse(set(name for name,_ in markup.nodes) & {'script','img','a','form','iframe'})
        self.assertFalse(any(k.startswith('on') or k in {'src', 'href', 'style', 'action'}
                             for _, attrs in markup.nodes for k in attrs))
        self.assertIn('Content-Security-Policy', html)

    def test_invalid_documents_fail_closed(self):
        doc = answer('F42')
        invalid = [None, 'null', '[]', 'not json', '['*1500+']'*1500, ' '*65537,
                   json.dumps(dict(doc, title='\udfff')), json.dumps(dict(doc, layout=[])),
                   json.dumps(dict(doc, panes=[])), json.dumps(dict(doc, panes=doc['panes']*4)),
                   '{"layout":"lead",' + json.dumps(doc)[1:]]
        for bad in [{'kind':'script', 'text':'alert(1)'}, {'kind':'note','text':'ok','href':'https://invalid.example'},
                    {'kind':'detail','open':1,'label':'标题','text':'内容'}, {'kind':'steps','items':[' ']}]:
            doc['panes'][0]['blocks'][0] = bad
            invalid.append(json.dumps(doc))
        for text in invalid:
            self.assertIsNone(preview_front('F42', text))
            self.assertFalse(any(c['ok'] for c in grade_front('F42', text)))
        self.assertIsNone(preview_front('UNKNOWN', json.dumps(answer('F41'))))


if __name__ == '__main__':
    unittest.main()
