"""Run the real phone ZIP with an in-memory Yandex transport and a private fake home."""
import contextlib
import io
import json
import runpy
import ssl
import sys
import unittest
from unittest.mock import patch

import test_light_map as fixtures
from natural import build_corridor


class PhoneComparison(unittest.TestCase):
    def setUp(self):
        self.house = fixtures.LightMap()
        self.house.setUp()
        self.addCleanup(self.house.doCleanups)
        self.zip = fixtures.SCRIPT.with_name('Jacob-Corridor.zip')
        self.refs = self.house.lights['extra3']
        self.group = '/v1.0/groups/private-group-extra3'
        self.paths = ['/v1.0/devices/'+r['id'] for r in self.refs]
        self.posts = []
        self.ack = {}
        self.responses = self.house.responses
        self.sent_states = {}
        for ref, path in zip(self.refs, self.paths):
            self.set_state(path, False)
            self.ack[ref['id']] = {'id':ref['id'], 'capabilities':[{
                'type':fixtures.mapping.ON_OFF, 'state':{'instance':'on',
                'action_result':{'status':'DONE'}}}]}
            self.sent_states[path] = True
        self.reply = {'status':'ok', 'devices':list(self.ack.values())[::-1]}

    def set_state(self, path, value):
        self.responses[path]['capabilities'][1]['state']['value'] = value

    def run_phone(self, choice='1', expected=0):
        case = self
        before = self.house.path.read_bytes()

        class Fake:
            def request(self, method, path, body=None, headers=None):
                case.assertEqual(headers['Authorization'], 'Bearer private-token')
                if method == 'GET':
                    case.assertIn(path, [case.group]+case.paths)
                    self.response = case.responses[path]
                    return
                case.assertEqual((method, path), ('POST', case.group+'/actions'))
                case.assertEqual(headers['Content-Type'], 'application/json')
                case.assertFalse(case.posts, 'duplicate command')
                case.posts.append(json.loads(body))
                for path, value in case.sent_states.items():
                    case.set_state(path, value)
                self.response = case.reply

            def getresponse(self):
                if isinstance(self.response, Exception):
                    raise self.response
                return fixtures.Reply(self.response)

            def close(self):
                pass

        def connect(host, timeout, context):
            self.assertEqual(host, 'api.iot.yandex.net')
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            return Fake()

        out = io.StringIO()
        with patch('http.client.HTTPSConnection', connect), patch('time.sleep'), \
                patch('pathlib.Path.home', return_value=self.house.root), patch('builtins.input', return_value=choice), \
                contextlib.redirect_stdout(out), patch.dict(sys.modules), self.assertRaises(SystemExit) as exit_info:
            runpy.run_path(str(self.zip),run_name='__main__')
        self.assertEqual(exit_info.exception.code,expected,out.getvalue())
        self.assertNotIn('private',out.getvalue())
        self.assertEqual(before, self.house.path.read_bytes())
        return out.getvalue()

    def test_rebuild(self):
        path = self.house.root/'trial.zip'
        build_corridor.build(path)
        self.assertEqual(path.read_bytes(), self.zip.read_bytes())

    def test_success_with_reversed_replies(self):
        out = self.run_phone()
        self.assertEqual(self.posts,[{'actions':[{'type':fixtures.mapping.ON_OFF,
                                                   'state':{'instance':'on','value':True}}]}])
        self.assertIn('Подтверждено 2/2',out)
        self.assertIn('Яндекса 2/2',out)

    def test_explicit_off_even_if_initial_state_matches(self):
        self.sent_states = dict.fromkeys(self.paths,False)
        self.assertIn('ещё до команды', self.run_phone('0'))
        self.assertIs(self.posts[0]['actions'][0]['state']['value'], False)

    def test_one_failed(self):
        self.ack[self.refs[1]['id']]['capabilities'][0]['state']['action_result'] = {
            'status':'ERROR','error_code':'DEVICE_UNREACHABLE','error_message':'private'}
        self.sent_states[self.paths[1]] = False
        out = self.run_phone(expected=1)
        self.assertIn('Лампа 1 · DONE · выкл → вкл',out)
        self.assertIn('Лампа 2 · UNREACHABLE · выкл → выкл',out)
        self.assertIn('Подтверждено 1/2',out)

    def test_lost_response_is_not_retried(self):
        self.reply = TimeoutError('private')
        out = self.run_phone(expected=1)
        self.assertEqual(len(self.posts),1)
        self.assertIn('Подтверждено 0/2 · нужное состояние 2/2',out)

    def test_duplicate_reply(self):
        self.reply['devices'] *= 2
        self.assertIn('Подтверждено 0/2', self.run_phone(expected=1))

    def test_no_redirect(self):
        self.reply = 302
        self.assertIn('HTTP_ERROR',self.run_phone(expected=1))
        self.assertEqual(len(self.posts),1)

    def test_cancel(self):
        self.run_phone('')
        self.assertFalse(self.posts)

    def test_rebound(self):
        self.responses[self.group]['devices'][0]['id'] = 'elsewhere'
        self.run_phone(expected=1)
        self.assertFalse(self.posts)

    def test_wrong_group(self):
        self.responses[self.group]['name'] = 'Люстра'
        self.run_phone(expected=1)
        self.assertFalse(self.posts)

    def test_offline(self):
        self.responses[self.paths[0]]['state'] = 'offline'
        self.run_phone(expected=1)
        self.assertFalse(self.posts)
