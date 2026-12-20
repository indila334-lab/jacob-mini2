"""Offline Duo upgrade and audio receipts. No changes to the speaker."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import test_house_ram as house
import test_switch_ram as ram

ROOT = ram.build.NATURAL
ZIP = Path(os.environ.get('JACOB_DUO_ZIP', ROOT/'termux/Jacob-Duo1-RAM.zip'))
OLD = ROOT/'termux/Jacob-House3-RAM.zip'
FW = '0.369.1.46.4778262943.20261013.299'


def seed(a):
    prev=runpy.run_path(str(OLD))['main'].__globals__
    prev['HOME']=a['HOME']
    data=ram.build.unpack(prev['installer_source']())[0]
    folder=prev['kit_path']()
    folder.mkdir(parents=True)
    (folder/'agent').write_bytes(data['agent'])
    (folder/'pcm-output-armhf').write_bytes(b'fake player')
    (a['HOME']/'xiaozhi_test.json').write_text(json.dumps(dict(uuid='test',mac='test')))
    ws=dict(url='wss://example.invalid',token='test')
    (a['HOME']/'xiaozhi_response.json').write_text(json.dumps(dict(websocket=ws)))
    return folder


class Duo(unittest.TestCase):
    def test_patch(self):
        with zipfile.ZipFile(ZIP) as z:
            items={k:z.read(k) for k in z.namelist()}
        self.assertEqual(items.pop('SHA256SUMS'),ram.build.manifest(items))
        a=runpy.run_path(str(ZIP))['main'].__globals__
        self.assertFalse('owner_file' in a)
        self.assertTrue(a['DUO'])
        self.assertIn(b'"$v/agent" duo',a['SCRIPT'])
        for bad in (b'/etc/init.d',b'/data/',b'quasar/q ',b'killall ',b'pkill '):
            self.assertNotIn(bad,a['SCRIPT'])
        self.addCleanup(os.umask,os.umask(0o077))
        with tempfile.TemporaryDirectory() as tmp:
            a['HOME']=Path(tmp)
            folder=seed(a)
            a['PINS']['pcm-output-armhf']=a['digest'](b'fake player')
            a['RELEASE']=a['digest'](''.join(f'{v}  {n}\n' for n,v in sorted(a['PINS'].items())).encode())
            a['connection']=lambda host:self.fail('connection during phone preparation')
            with patch.object(sys,'argv',[str(ZIP),'--prepare']),redirect_stdout(io.StringIO()):
                a['main']()
                a['main']()
            self.assertEqual(a['digest']((a['kit_path']()/'agent').read_bytes()),json.loads(items['release.json'])['sha256']['agent'])
            (folder/'agent').write_bytes(b'changed')
            with self.assertRaises(SystemExit):
                a['files_for_trial']()

    def test_trial(self):
        self.launch(FW)

    def test_other_firmware(self):
        self.launch('0.369.1.47')

    def launch(self,version):
        m=ram.Model()
        self.addCleanup(m.doCleanups)
        load=ram.load
        def prepared():
            a=load()
            orig=a['files_for_trial']
            def ready():
                seed(a)
                return orig()
            a['files_for_trial']=ready
            return a
        with patch.object(ram,'ZIP',ZIP),patch.object(ram,'load',prepared):
            m.setUp()
        (m.root/'stock/version_full').write_text(version)
        m.files.pop('capture')
        m.files['agent']=house.House3.agent.replace(b'home-lights',b'duo').replace(
            b'"Missed":0,',b'"Missed":1,"LastIssue":"PCM_WRITE","Audio":{"DecodedMS":2400,"DrainedMS":2400},"IssueAudio":{"DecodedMS":870,"DrainedMS":0},')
        m.repin()
        a=m.a
        a['connection']=lambda host:m.ssh
        a['files_for_trial']=lambda:m.files
        a['fetch_home']=lambda *args:self.fail('home request')
        send=a['manage']
        calls=[]
        def manage(ssh,run,command,secret=b''):
            if command=='trial':
                self.assertEqual(set(json.loads(secret)),{'url','token','mac','uuid'})
            calls.append(command)
            result=send(ssh,run,command,secret)
            if command=='poll' and '"State":"ARMED"' in result and 'stop' not in calls:
                raise KeyboardInterrupt
            return result
        a['manage']=manage
        self.addCleanup(os.umask,os.umask(0o077))
        with patch.object(sys,'argv',[str(ZIP),'--trial']),redirect_stdout(io.StringIO()) as out, \
                patch.object(a['secrets'],'token_hex',side_effect=lambda n:'1'*24 if n==12 else os.urandom(n).hex()):
            if version!=FW:
                with self.assertRaisesRegex(SystemExit,'46'):
                    a['main']()
                self.assertFalse(calls)
                return
            a['main']()
            sys.argv[1]='--status'
            a['main']()
        self.assertEqual(calls.count('trial'),1)
        self.assertIn('HOUSE_COPY_VERIFIED',out.getvalue())
        self.assertIn('PCM_WRITE',out.getvalue())
        self.assertIn('870 мс',out.getvalue())
        self.assertIn('2400 мс',out.getvalue())
        self.assertIn('ALICE_UP',out.getvalue())
        self.assertEqual(m.snapshot(),m.flash)
        self.assertFalse((m.root/'calls').exists())
