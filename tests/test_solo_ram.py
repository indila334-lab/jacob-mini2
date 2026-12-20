"""End-to-end launch with real child processes and fake hardware/credentials."""
import json
import os
import sys
import unittest
from unittest.mock import patch
import zipfile

import test_switch_ram as ram


KIT = ram.build.NATURAL/'termux/Jacob-Solo-RAM.zip'
SPEAKER = b'''#!/bin/sh
set -eu
d=$2
echo '1 ARMED' > "$d/prompt"
echo ARMED > "$d/state"
i=1
while [ ! -f "$d/voice_stop" ]; do
  echo "$i" > "$d/pulse"
  i=$((i+1))
  sleep 0.3
done
''' + ram.AGENT[ram.AGENT.index(b'printf '):].replace(b'"extra_changes":1', b'"extra_changes":0')


class Solo(unittest.TestCase):
    def setUp(self):
        m = self.m = ram.Model()
        self.addCleanup(m.doCleanups)
        with patch.object(ram, 'ZIP', KIT):
            m.setUp()
        m.files['agent'] = SPEAKER
        m.repin()
        home = m.a['HOME']
        (home/'xiaozhi_test.json').write_text(json.dumps(dict(uuid='test', mac='test')))
        ws = dict(url='wss://example.invalid', token='fixture')
        (home/'xiaozhi_response.json').write_text(json.dumps(dict(websocket=ws)))
        m.a['connection'] = lambda host: m.ssh
        m.a['files_for_trial'] = lambda: m.files

    def phone(self, *args, success=True):
        # The whole Python launcher exits. The rig cannot keep polling on its
        # behalf. Use a standard pipe to detect inherited terminal handles.
        m = self.m
        r,w = os.pipe()
        pid = os.fork()
        if pid == 0:
            try:
                os.close(r)
                os.dup2(w, 1)
                os.dup2(w, 2)
                sys.stdout = os.fdopen(1, 'w', buffering=1)
                sys.stderr = sys.stdout
                sys.argv = [str(KIT), *args]
                m.a['secrets'].token_hex = lambda n: m.run_id if n == 12 else os.urandom(n).hex()
                m.a['main']()
            except BaseException as exc:
                print(type(exc).__name__, str(exc))
                os._exit(1)
            os._exit(0)
        os.close(w)
        with os.fdopen(r) as out:
            message = out.read()
        _, status = os.waitpid(pid, 0)
        self.assertEqual(status == 0, success, message)
        self.assertNotIn('fixture', message)
        return message

    def test_disconnect_and_collect(self):
        m = self.m
        self.assertIn('SOLO_READY', self.phone())
        self.assertFalse((m.d/'client.json').exists())
        self.assertFalse((m.d/'phone').exists())
        self.assertFalse((m.root/'running').exists())
        self.assertTrue((m.d/'solo').exists())
        start = int((m.d/'watch').read_text())
        self.assertIn('SOLO_READY', self.phone())
        self.assertEqual((m.root/'calls').read_text().split(), ['stop'])
        self.m.wait(lambda: int((m.d/'watch').read_text().strip() or '0') > start)
        (m.d/'voice_stop').touch()
        m.wait(lambda: (m.d/'exit').exists())
        self.assertTrue((m.root/'running').exists())
        msg = self.phone('--status')
        for s in ('RAM_TRIAL_SAVED turns=2','PHONE_COPY_VERIFIED files=15','STOCK_RESTORE=confirmed'):
            self.assertIn(s, msg)
        self.assertIn('PHONE_COPY_VERIFIED files=15', self.phone('--status'))
        self.assertEqual((m.root/'calls').read_text().split(), ['stop','start'])

    def test_no_second_start_and_explicit_stop(self):
        self.assertIn('SOLO_READY', self.phone())
        self.assertIn('SOLO_READY', self.phone('--status'))
        self.assertIn('STOCK_RESTORE=confirmed', self.phone('--stop'))
        self.assertEqual((self.m.root/'calls').read_text().split(), ['stop','start'])

    def test_recover_staged_and_busy(self):
        m = self.m
        m.a['prepare'](m.files)
        m.stage()
        m.a['remember'](m.a['root']()/('solo-'+m.a['RELEASE']+'.json'), m.run_id)
        self.assertIn('не начался', self.phone('--status'))
        lock = m.root/'shm/jacob-independent-capture.lock'
        lock.mkdir()
        try:
            self.assertIn('уже занят', self.phone(success=False))
        finally:
            lock.rmdir()
        self.assertFalse((m.root/'calls').exists())

    def test_no_mic_no_success(self):
        m = self.m
        m.files['agent'] = b'#!/bin/sh\nsleep 0.5\nexit 6\n'
        m.repin()
        msg = self.phone(success=False)
        self.assertNotIn('SOLO_READY ·', msg)
        self.assertIn('STOCK_RESTORE=confirmed', msg)

    @unittest.skipUnless(os.getenv('JACOB_TEST_SOLO_LONG'), 'real-time local watchdog test')
    def test_untethered(self):
        import time
        m = self.m
        self.assertIn('SOLO_READY', self.phone())
        before = time.monotonic()
        time.sleep(77)
        self.assertGreater(int((m.d/'watch').read_text()), 65)
        self.assertTrue((m.d/'solo').exists())
        self.assertFalse((m.d/'exit').exists())
        self.assertFalse((m.root/'running').exists())
        self.assertFalse((m.d/'phone').exists())
        print('Solo launcher absent for %.1fs' % (time.monotonic()-before))
        (m.root/'gpio').write_text('0')
        m.wait(lambda: (m.d/'exit').exists())
        self.assertEqual((m.d/'restore').read_text().strip(), 'confirmed')
        self.assertEqual((m.root/'calls').read_text().split(), ['stop','start'])


class Inventory(unittest.TestCase):
    def test_talk_preserved(self):
        meta = json.loads((ram.build.NATURAL/'solo-ram-release.json').read_bytes())
        self.assertEqual(ram.build.sha(KIT.read_bytes()), meta['termux_zip_sha256'])
        with zipfile.ZipFile(KIT) as z:
            items = {name:z.read(name) for name in z.namelist()}
        self.assertEqual(items.pop('SHA256SUMS'), ram.build.manifest(items))
        files, pins, sums = ram.build.unpack(items['__main__.py'])
        self.assertEqual(sums, items['DEVICE.sha256'])
        self.assertEqual(pins, meta['sha256'])
        talk = json.loads((ram.build.NATURAL/'talk-ram-release.json').read_bytes())
        self.assertEqual(set(pins), set(talk['sha256']))
        self.assertEqual({k for k in pins if pins[k] != talk['sha256'][k]},
                         {'common.sh','controller.sh','trial.sh'})
        self.assertNotIn(b'phone_present', files['controller.sh'])
        for check in (b'unmuted', b'guardian_lost', b'progress_stalled', b'stock_restarted'):
            self.assertIn(check, files['controller.sh'])
