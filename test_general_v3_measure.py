from unittest import TestCase
from general_v3_measure import abnormal_checks, ability_profile, diagnostics, outcome


class MeasurementTests(TestCase):
    def test_partial_credit_and_coverage_are_distinct(self):
        report = dict(measurement=dict(task_levels={'a':'进阶','b':'高难','c':'高难','d':'极限','e':'高难'}),
                      weights={'x':dict(planned=3), 'y':dict(planned=2)},
                      results=[dict(id='a',group='x',points=1),dict(id='b',group='x',points=.5),
                               dict(id='c',group='y',points=0),dict(id='e',group='x',points=None)])
        profile = ability_profile(report)['profile']
        self.assertEqual(profile['overall'], dict(full=1, graded=3, planned=5, full_rate=33.33, mean=50))
        self.assertEqual(profile['groups']['x'], dict(full=1, graded=2, planned=3, full_rate=50, mean=75))
        self.assertEqual(profile['levels']['高难'], dict(full=0, graded=2, planned=3, full_rate=0, mean=25))
        self.assertIsNone(profile['levels']['极限']['full_rate'])
        self.assertIsNone(profile['levels']['极限']['mean'])
        report['measurement'].clear()
        self.assertEqual(ability_profile(report), {})

    def test_form_and_catalog_agree_without_disclosing_solutions(self):
        import json
        from collections import Counter
        from studio_run import new_report
        from studio_server import Page
        from test_studio_keys import Page as Request
        serial = new_report('demo')['measurement']
        self.assertEqual(serial, new_report('demo', concurrency=8)['measurement'])
        status, body = Page.do_GET(Request('/api/status'))
        catalog = json.loads(body)['task_catalog']
        self.assertEqual(status, 200)
        self.assertEqual(len(catalog), 102)
        self.assertEqual([t['id'] for t in catalog], serial['task_ids'])
        self.assertEqual({t['id']:t['level'] for t in catalog}, serial['task_levels'])
        self.assertEqual(Counter(serial['task_levels'].values()), {'进阶':16, '高难':52, '极限':34})
        self.assertEqual(len({t['prompt'] for t in catalog}), 102)
        for t in catalog:
            self.assertEqual(set(t), {'id', 'title', 'group', 'level', 'prompt'})

    def test_ambiguous_json_and_invalid_numbers(self):
        from score import extract
        for answer in ('{"k":1,"k":2}', '{"k":{"x":1,"x":0}}', '{"k":1e9999}', '{"k":NaN}',
                       '{"k":Infinity}', r'{"k":"\ud800"}'):
            self.assertIsNone(extract(answer))

    def test_provider_terminals(self):
        for finish in ('length','max_tokens','max_output_tokens','malformed_function_call','tool_calls','stop'):
            row = {'http':200,'finish':finish,'answer':''}
            self.assertFalse(abnormal_checks(row)[0]['ok'])
        self.assertEqual(abnormal_checks({'http':200,'error':'timeout','finish':'length'}),[])
        self.assertEqual(abnormal_checks({'http':503}),[])
        self.assertEqual(outcome(None,'length'),'missing')

    def test_messages_must_have_message_stop(self):
        row={'protocol':'messages','http':200,'finish':'end_turn','answer':''}
        self.assertEqual(abnormal_checks(row),[])
        self.assertFalse(abnormal_checks(dict(row,done=True))[0]['ok'])
        self.assertFalse(abnormal_checks(dict(row,done=True,finish='tool_use'))[0]['ok'])

    def test_discrete_count_is_exact(self):
        from studio_challenge import matches
        self.assertFalse(matches(3.0000005,3))
        self.assertTrue(matches(3.0,3))

    def test_failed_request_still_counts_as_attempted_item(self):
        r = {'results':[{'id':'A','outcome':'full'},{'id':'T','outcome':'partial'}],
             'requests':[{'phase':'多轮工具','id':'T-1'},{'phase':'多轮工具','id':'T-2'},
                         {'phase':'能力','id':'B'},{'phase':'连接','id':'probe'}],
             'measurement':{'task_ids':['A','T','B','C']}}
        self.assertEqual(diagnostics(r),dict(full=1,partial=1,wrong=0,truncated=0,missing=1,unattempted=1))
