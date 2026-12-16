"""Use the issued handoff client without starting a speaker or using a network."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import shutil
import sys
import unittest
from unittest.mock import patch

import test_light_map as fixtures


class Comparison(unittest.TestCase):
    def setUp(self):
        self.h = h = fixtures.LightMap()
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.words = {'люстру': 'extra1'}
        h.save()
        self.kit = h.root/'Jacob-Switch6-RAM.zip'
        shutil.copyfile(fixtures.SCRIPT.with_name(self.kit.name), self.kit)
        self.key = '/v1.0/groups/private-group-extra1'
        h.responses[self.key]['name'] = 'Люстра'
        self.refs = h.lights['extra1']
        self.paths = ['/v1.0/devices/'+r['id'] for r in self.refs]
        self.ok = 3
        self.posts = []
        self.lost = False

    def compare(self, choice='1', code=0):
        case = self
        h = self.h
        for path in self.paths:
            h.responses[path]['capabilities'][1]['state']['value'] = choice == '0'
        class Transport:
            def request(self, method, path, body=None, headers=None):
                case.assertEqual(headers['Authorization'],'Bearer private-token')
                if method == 'GET':
                    case.assertIn(path,case.paths+[case.key])
                    self.response = h.responses[path]
                    return
                case.assertEqual((method,path),('POST',case.key+'/actions'))
                case.assertFalse(case.posts)
                value = json.loads(body)['actions'][0]['state']['value']
                case.posts.append(value)
                if case.lost:
                    raise TimeoutError('private')
                self.response = dict(status='ok',devices=[])
                for i, ref in enumerate(case.refs):
                    if i < case.ok:
                        h.responses[case.paths[i]]['capabilities'][1]['state']['value'] = value
                        ack = dict(status='DONE')
                    else:
                        ack = dict(status='ERROR',error_code='DEVICE_UNREACHABLE',error_message='private')
                    cap = dict(type=fixtures.mapping.ON_OFF,state=dict(instance='on',action_result=ack))
                    self.response['devices'].insert(0,dict(id=ref['id'],capabilities=[cap]))

            def getresponse(self):
                return fixtures.Reply(self.response)

            def close(self):
                pass

        before = h.path.read_bytes()
        out = io.StringIO()
        with patch('pathlib.Path.home',return_value=h.root),patch.dict(sys.modules), \
                patch.object(sys,'path',sys.path.copy()),patch('time.sleep'), \
                patch('http.client.HTTPSConnection',return_value=Transport()) as client, \
                patch('subprocess.run',side_effect=AssertionError('no SSH')), \
                patch('builtins.input',return_value=choice),redirect_stdout(out), \
                self.assertRaises(SystemExit) as result:
            runpy.run_path(str(fixtures.SCRIPT.with_name('Jacob-Chandelier.py')),run_name='__main__')
        self.assertEqual(result.exception.code,code)
        self.assertNotIn('private',out.getvalue())
        self.assertEqual(h.path.read_bytes(),before)
        if not self.posts and code != 1:
            client.assert_not_called()
        return out.getvalue()

    def test_on(self):
        self.assertIn('Яндекса 3/3',self.compare())
        self.assertEqual(self.posts,[True])

    def test_off(self):
        self.assertIn('Яндекса 3/3',self.compare('0'))
        self.assertEqual(self.posts,[False])

    def test_same_failure(self):
        self.ok = 0
        self.assertEqual(self.compare(code=1).count('UNREACHABLE'),3)

    def test_one_unavailable(self):
        self.ok = 2
        self.assertIn('Лампа 3 · UNREACHABLE',self.compare(code=1))

    def test_lost_post(self):
        self.lost = True
        self.assertEqual(self.compare(code=1).count('UNKNOWN'),3)
        self.assertEqual(len(self.posts),1)

    def test_different_group(self):
        self.h.responses[self.key]['devices'][0]['id'] = 'other'
        self.compare(code=1)
        self.assertFalse(self.posts)

    def test_cancel(self):
        self.compare('')
        self.assertFalse(self.posts)

    def test_changed_kit(self):
        self.kit.write_bytes(b'not a zip')
        self.compare(code='SWITCH6_KIT_ERROR · исходный ZIP не найден или изменён. Свет не трогали.')
        self.assertFalse(self.posts)
