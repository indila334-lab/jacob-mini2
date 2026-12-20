"""RAM handoff with fake ALSA, cloud and lamps. Never contact an account."""
from contextlib import redirect_stdout
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock
import zipfile

import test_switch_ram as ram
import test_light_map as mapping


ROOT = Path(__file__).resolve().parents[1]/'natural'
ZIP = Path(os.environ.get('JACOB_SIX_ZIP', ROOT/'termux/Jacob-Switch6-RAM.zip'))


class Release(unittest.TestCase):
    def test_inventory(self):
        info = json.loads((ZIP.parent.parent/'switch6-ram-release.json' if ZIP.parent.name=='termux'
                           else ZIP.parent/'switch6-ram-release.json').read_text())
        self.assertEqual(info['termux_zip_sha256'],hashlib.sha256(ZIP.read_bytes()).hexdigest())
        self.assertFalse(info['hardware_verified'])
        self.assertEqual(info['flash_kib'],0)
        with zipfile.ZipFile(ZIP) as z:
            items = {k:z.read(k) for k in z.namelist()}
            self.assertEqual(items.pop('SHA256SUMS'),ram.build.manifest(items))
            self.assertEqual(items['handoff.py'],(ROOT/'ram/handoff.py').read_bytes())
            self.assertEqual(items['light_map.py'],(ROOT/'termux/Jacob-Map.py').read_bytes())
            files,pins,sums = ram.build.unpack(items['__main__.py'])
            self.assertEqual(sums,items['DEVICE.sha256'])
            self.assertEqual(pins,info['sha256'])
            self.assertEqual(ram.build.sha(sums),info['release'])
            self.assertIn(b'REQUEST_ON',files['common.sh'])


class Chandelier(unittest.TestCase):
    config_keys = {'url','mac','uuid','token','chandelier'}

    def setUp(self):
        self.session = patch.object(ram, 'ZIP', ZIP)
        self.session.start()
        self.addCleanup(self.session.stop)
        self.model = m = ram.Model()
        m.setUp()
        self.addCleanup(m.doCleanups)
        m.files['agent'] = ram.AGENT.replace(b'FINISH_COMMAND',b'REQUEST_ON').replace(
            b'"turns":2', b'"turns":1').replace(b'"extra_changes":1', b'"extra_changes":0')
        m.files['agent'] = b'\n'.join(l for l in m.files['agent'].splitlines() if b'GROUP3' not in l)+b'\n'
        m.repin()
        a = self.a = m.a
        home = a['HOME']
        self.house = h = mapping.LightMap()
        h.setUp()
        self.addCleanup(h.doCleanups)
        h.path = a['home_path'](home)
        h.words = {'люстра':'extra1'}
        h.save()
        self.key = '/v1.0/groups/private-group-extra1'
        h.responses[self.key]['name'] = 'Люстра'
        self.refs = h.lights['extra1']
        (home/'xiaozhi_test.json').write_text(json.dumps({'mac':'test','uuid':'test'}))
        (home/'xiaozhi_response.json').write_text(json.dumps({'websocket':{'url':'wss://example.invalid','token':'fixture'}}))
        a['connection'] = lambda host:m.ssh
        a['files_for_trial'] = lambda:m.files
        remote = a['remote']
        def verified(ssh,cmd,data=b''):
            if data.startswith(b'{"url"'):
                self.assertEqual(set(json.loads(data)), self.config_keys)
                self.assertNotIn(b'private',data)
            return remote(ssh,cmd,data)
        a['remote'] = verified
        self.posts = []
        case = self
        class Stub:
            def request(self, method, path, body=None, headers=None):
                case.assertEqual(headers['Authorization'],'Bearer private-token')
                if method == 'GET':
                    self.value = h.responses[path]
                    return
                case.assertEqual((method,path),('POST',case.key+'/actions'))
                case.assertEqual((m.root/'calls').read_text(),'stop\nstart\n')
                case.assertTrue((m.root/'running').exists())
                case.assertEqual((a['root']() / ('baseline-'+m.run_id) / 'verification').read_text(),
                                 'STOCK_RESTORE=confirmed\n')
                case.posts.append(json.loads(body)['actions'][0]['state']['value'])
                self.value = {'status':'ok','devices':[]}
                for r in reversed(case.refs):
                    h.responses['/v1.0/devices/'+r['id']]['capabilities'][1]['state']['value'] = case.posts[-1]
                    self.value['devices'].append(dict(id=r['id'],capabilities=[dict(type=mapping.mapping.ON_OFF,
                        state=dict(instance='on',action_result=dict(status='DONE')))]))

            def getresponse(self):
                return mapping.Reply(self.value)

            def close(self):
                pass
        self.enterContext(patch('http.client.HTTPSConnection',return_value=Stub()))
        self.enterContext(patch.object(sys,'path',[str(ZIP)]+sys.path))
        self.enterContext(patch.dict(sys.modules))
        self.handoff = importlib.import_module('handoff')

    def invoke(self,*args):
        log = io.StringIO()
        with patch.object(sys,'argv',[str(ZIP),*args]), redirect_stdout(log), \
                patch.object(self.a['secrets'],'token_hex',side_effect=lambda n:'1'*(2*n)):
            self.a['main']()
        self.assertNotIn('private',log.getvalue())
        return log.getvalue()

    def test_fresh_then_resume(self):
        text = self.invoke('--trial','--chandelier')
        self.assertIn('Подтверждено 3/3',text)
        self.assertLess(text.index('STOCK_RESTORE=confirmed'),text.index('HANDOFF ·'))
        self.invoke('--resume',self.model.run_id)
        self.assertEqual(self.posts,[True])
        self.assertEqual(self.model.flash,self.model.snapshot())

    def test_ctrl_c_does_not_dispatch(self):
        with patch.dict(self.a, {'stage':lambda *a:None,'manage':lambda *a:'STARTED='+self.model.run_id}), \
                patch.dict(self.a, {'watch':Mock(
                    side_effect=[KeyboardInterrupt(),dict(end='REQUEST_ON',turns=1)])}):
            self.invoke('--trial','--chandelier')
        self.assertFalse(self.posts)

    def test_cancel_and_guard(self):
        a, h = self.a, self.handoff
        plan = h.prepare_lights(a['HOME'])
        def deliver(receipt):
            h.after_restore(a['HOME'],a['HOME'],plan,receipt,lambda:False)
        with redirect_stdout(io.StringIO()),patch('time.sleep'):
            deliver(None)
            deliver(dict(end='REQUEST_CANCEL',turns=1))
            deliver(dict(end='REQUEST_ON',turns=1,run=self.model.run_id))
        self.assertFalse(self.posts)

    def test_missing_restore_and_stale_receipt(self):
        a = self.a
        with self.assertRaises((SystemExit,ValueError)):
            a['finish'](self.model.run_id,self.model.files,['SAVED','{}','0'*64,
                        'STOCK_RESTORE=unconfirmed'],a['Display']())
        raw = '{"end":"REQUEST_ON","run":"old"}'
        with self.assertRaises((SystemExit,ValueError)):
            a['checked_outcome'](raw,self.model.run_id,a['digest']((raw+'\n').encode()))
        self.assertFalse(self.posts)

    def test_changed_members(self):
        h, folder = self.handoff,self.a['HOME']
        plan = h.prepare_lights(folder)
        self.house.responses[self.key]['devices'][1]['id']='wrong'
        with redirect_stdout(io.StringIO()),patch('time.sleep'):
            h.after_restore(folder,folder,plan,dict(end='REQUEST_OFF',turns=1,run=self.model.run_id),lambda:True)
        self.assertFalse(self.posts)
