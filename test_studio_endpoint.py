"""Submission and network boundaries, using synthetic credentials and offline sockets."""
import json
import socket
import ssl
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import studio_endpoint as net
import studio_provider as provider
import studio_server as server
from test_studio_keys import post


class EndpointTests(unittest.TestCase):
    key = 'offline-test-key'
    base = 'https://beidaotoken.cloud/v1beta'

    def test_submission_rejects_unsafe_or_ambiguous_routes(self):
        for path in ('/api/runs', '/api/queue'):
            for base in ('http://example.com/v1', 'https://@example.com/v1', 'https://example.com/../v1',
                         'https://example.com/%2e%2e/v1','https://example.com/v1?', 'https://example.com/v1#',
                         'https://example.com/v1\\evil','https://example.com:0/v1','https://[::1]/v1',
                         'https://169.254.169.254/v1','https://localhost/v1','https://example.localhost/v1',
                         'https://2130706433/v1','https://127.1/v1', f'https://example.com/{self.key}/v1'):
                with self.subTest(base=base):
                    status, data=post(path, dict(model='demo',api_key=self.key,base_url=base,protocol='chat'))
                    self.assertEqual(status,400)
                    self.assertNotIn(self.key,data)
            for model,protocol in [('demo','auto'),('demo','unknown'),('team/model','gemini')]:
                self.assertEqual(post(path, dict(model=model,api_key=self.key,base_url=self.base,protocol=protocol))[0],400)

    def test_queue_retains_each_submission_route(self):
        with patch.object(server,'QUEUE',[]), patch.object(server,'CURRENT',{'id':'busy'}):
            for base, protocol in [(self.base+'/','gemini'), ('https://other.example/v1','chat')]:
                status,body=post('/api/queue',dict(model='demo',api_key=self.key,base_url=base,protocol=protocol))
                self.assertEqual(status,202)
                self.assertNotIn(self.key,body)
                self.assertEqual((json.loads(body)['queue'][-1]['base_url'],server.QUEUE[-1].protocol),(base.rstrip('/'),protocol))
            with patch.object(server,'run'), patch.object(server,'start_report_locked') as start:
                server.run_one({},None,self.key)
                start.assert_called_once_with('demo','challenge',self.key,self.base,'gemini',1)

    def test_custom_protocol_request_urls_headers_and_payloads(self):
        for protocol,suffix,auth in [('gemini','/models/demo:streamGenerateContent?alt=sse','X-goog-api-key'),
                                    ('chat','/chat/completions','Authorization'),('responses','/responses','Authorization'),
                                    ('messages','/messages','X-api-key')]:
            target,=provider.routes('demo',self.key,self.base,protocol)
            with patch.object(provider,'open_public',side_effect=HTTPError('',302,'redirect',{},None)) as opener:
                result=provider.send(dict(id='probe',messages=[dict(role='user',content='x')],cap=32),target)
                self.assertEqual(result['http'],302)
                opener.assert_called_once()
                req=opener.call_args.args[0]
                self.assertEqual(req.full_url,self.base+suffix)
                self.assertNotIn(self.key, req.full_url)
                self.assertIn(self.key,req.get_header(auth))
                if protocol=='gemini':
                    self.assertEqual(json.loads(req.data)['generationConfig'],{'maxOutputTokens':32})

    def test_checked_dns_answers_are_pinned_before_tls(self):
        public=(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))
        for ip in ('127.0.0.1','192.168.1.1','100.64.1.1','224.0.0.1','::1','::ffff:7f00:1','2002:7f00:1::'):
            family=socket.AF_INET6 if ':' in ip else socket.AF_INET
            bad=(family,socket.SOCK_STREAM,6,'',(ip,443))
            with patch.object(socket,'getaddrinfo',return_value=[public,bad]), patch.object(socket,'socket') as sock:
                with self.assertRaises(OSError):
                    net.connect_public(('relay.example',443),5)
                sock.assert_not_called()
        with patch.object(socket,'getaddrinfo',side_effect=[[public],AssertionError('second resolution')]) as dns, patch.object(socket,'socket') as sock:
            conn=net.PublicHTTPSConnection('relay.example',timeout=5)
            self.assertTrue(conn._context.check_hostname)
            self.assertEqual(conn._context.verify_mode,ssl.CERT_REQUIRED)
            with patch.object(conn._context,'wrap_socket') as tls:
                conn.connect()
                tls.assert_called_once_with(sock.return_value,server_hostname='relay.example')
            dns.assert_called_once_with('relay.example.',443,type=socket.SOCK_STREAM)
            sock.return_value.connect.assert_called_once_with(('8.8.8.8',443))
