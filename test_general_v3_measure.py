from unittest import TestCase
from general_v3_measure import abnormal_checks, diagnostics, outcome


class MeasurementTests(TestCase):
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
