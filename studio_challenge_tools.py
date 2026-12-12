"""Isolated case files with discoverable records and optimistic writes."""
from copy import deepcopy
import json

from score import extract
from studio_challenge import matches
from v6_tools import TOOLS as V6_TOOLS

RULES=(' 每轮返回一个 JSON 对象。可调用 {"catalog":true}、{"read":"文档ID"}、'
       '{"commit":{"rev":整数,"values":对象}}（原子替换业务值，版本必须匹配；本地虚构账本，仅一次写机会）或 '
       '{"answer":对象}。提交前必须读齐本次适用的业务资料、修订和账本，随后交付答案。'
       '查询顺序自定。最多 10 轮，包含最终回答。')

TOOLS=[
    dict(id='T21',group='tools',level='进阶',title='跨版规则与结算入账',
         prompt='结算工单 J19 的 6 月 12 日账目。在写入前核实应采用的合同、费率修订、冲销和账本版本。'
                '写入字段 taxable（计费件数）、net（应付分）；最终 answer 填 contract（有效合同 ID）、taxable、net、new_rev（提交后版本）。',
         catalog={'工单 J19':'j19','旧工单 J18':'j18','合同索引':'contracts','当前账本':'book'},
         docs={'j19':{'team':'east','day':'06-12','ledger':'book','settled_events':'e41','plan':'P'},
               'j18':{'team':'west','day':'06-11'},
               'contracts':{'P/east':[{'id':'c11','from':'06-01','to_exclusive':'06-12'},{'id':'c12','from':'06-12','to_exclusive':'07-01'}]},
               'c11':{'all_units':12},'c12':{'free':2,'first_5_chargeable':11,'later':7,'revision_note':'am7'},
               'am7':{'effective':'06-12','change':'第 5 个应计费件起单价 8 分，头四件仍每件 11 分；免计件数不变'},
               'e41':{'rows':[['q',9],['w',5],['q',9],['z',-3],['v',-1]],'rule':'按事件 ID 去重再合计，负数是冲销；最后扣免计件。'},
               'book':{'rev':17,'values':{'taxable':0,'net':0}}},
         book='book',needed=['j19','contracts','c12','am7','e41','book'],values={'taxable':8,'net':76},
         final={'contract':'c12','taxable':8,'net':76,'new_rev':18}),
    dict(id='T22',group='tools',level='高难',title='发布门禁与回滚批次',
         prompt='核对服务 S 本轮候选版本。选择满足门禁的最高整数版本，并将放量范围写回当前状态。'
                '提交 version、regions（字母升序字符串数组）；最终 answer 填 version、regions、rejected（比选中版本新的候选版本号，降序）、new_rev。',
         catalog={'服务 S 本轮':'roll','上轮总结':'old','线上状态':'live','门禁目录':'policy'},
         docs={'roll':{'candidates':'b67','generation':'G4','regions':'sites'},
               'old':{'曾推荐':53,'有效轮次':'G3'},'live':{'rev':23,'values':{'version':44,'regions':['a']}},
               'policy':{'G3':'g3','G4':'g4'},'g3':{'require':'canary only'},
               'g4':{'required':['signed','smoke','replay'],'region_rule':'先校验全局门禁，按版本从高到低选首个至少有两个获准区域的版本。区域须 min<=version<=max 且非 frozen。'},
               'b67':{'rows':[[55,True,True,False],[54,True,True,True],[53,True,True,True],[52,True,True,True]],'columns':['version','signed','smoke','replay']},
               'sites':{'a':[49,55,False],'b':[50,53,False],'c':[45,55,True],'d':[49,52,False],'columns':['min','max','frozen']}},
         book='live',needed=['roll','policy','g4','b67','sites','live'],values={'version':53,'regions':['a','b']},
         final={'version':53,'regions':['a','b'],'rejected':[55,54],'new_rev':24}),
] + V6_TOOLS


def refs(value):
    if isinstance(value,str):
        yield value
    elif isinstance(value,dict):
        for item in value.values():
            yield from refs(item)
    elif isinstance(value,list):
        for item in value:
            yield from refs(item)


class CaseSession:
    def __init__(self,task):
        self.task=task
        self.docs=deepcopy(task['docs'])
        self.available=set()
        self.seen=set()
        self.written=False
        self.spent=False
        self.answer=None

    def apply(self,text):
        action=extract(text)
        if not isinstance(action,dict) or len(action)!=1:
            return {'error':'每轮须有且只有一个操作'}
        kind,arg=next(iter(action.items()))
        if kind=='answer':
            self.answer=arg if isinstance(arg,dict) else {}
            return {}
        if kind=='commit':
            if self.spent:
                return {'error':'写入机会已使用'}
            self.spent=True
            book=self.docs[self.task['book']]
            if not isinstance(arg,dict) or type(arg.get('rev')) is not int or arg['rev']!=book['rev'] or not isinstance(arg.get('values'),dict):
                return {'error':'写入被拒绝，版本或格式不符'}
            # A plausible but wrong patch really changes the isolated state.
            book.update(rev=book['rev']+1,values=arg['values'])
            self.written=set(self.task['needed']).issubset(self.seen)
            return {'committed_rev':book['rev']}
        if kind=='catalog' and arg is True:
            data=self.task['catalog']
        elif kind=='read' and isinstance(arg,str) and arg in self.available and arg in self.docs:
            self.seen.add(arg)
            data=self.docs[arg]
        else:
            return {'error':'未发现此记录或未知操作'}
        self.available.update(v for v in refs(data) if v in self.docs)
        return data

    def checks(self):
        task=self.task
        book=self.docs[task['book']]
        correct_write=self.written and matches(book['values'],task['values'])
        answers=self.answer or {}
        checks=[dict(label='依据齐全后落账',ok=self.written,detail='提交前须读齐 '+', '.join(task['needed'])),
                dict(label='实际落账内容',ok=correct_write,detail=json.dumps(book['values'],ensure_ascii=False))]
        for k,v in task['final'].items():
            correct=k in answers and matches(answers[k],v)
            if k=='new_rev':
                correct=correct and correct_write and book['rev']==v
            checks.append(dict(label=k,ok=correct,detail=f'应为 {v!r}，返回 {answers.get(k)!r}'))
        return checks

