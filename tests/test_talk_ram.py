"""Talk launcher in the private Switch RAM model. No real speaker or account."""
from contextlib import redirect_stdout
import io
import json
import os
import sys
import unittest
from unittest.mock import patch
import zipfile

import test_switch_ram as ram


KIT = ram.build.NATURAL / 'termux/Jacob-Talk-RAM.zip'


class Talk(unittest.TestCase):
    def test_inventory(self):
        meta = json.loads((ram.build.NATURAL/'talk-ram-release.json').read_bytes())
        self.assertEqual(ram.build.sha(KIT.read_bytes()), meta['termux_zip_sha256'])
        self.assertEqual(meta['flash_kib'], 0)
        self.assertEqual(meta['follow_seconds'], 30)
        with zipfile.ZipFile(KIT) as z:
            items = {name: z.read(name) for name in z.namelist()}
        self.assertEqual(items.pop('SHA256SUMS'), ram.build.manifest(items))
        self.assertEqual({name for name in items if '/' not in name},
                         {'__main__.py', 'DEVICE.sha256', 'release.json'})
        for value in (b'fetch_home(', b'home_token(', b'--chandelier', b'--quick-light', b'lights.json'):
            self.assertNotIn(value, items['__main__.py'])
        _, pins, sums = ram.build.unpack(items['__main__.py'])
        self.assertEqual(sums, items['DEVICE.sha256'])
        self.assertEqual(pins, meta['sha256'])
        fresh = json.loads((ram.build.NATURAL/'fresh-ram-release.json').read_bytes())
        self.assertEqual(set(pins), set(fresh['sha256']))
        self.assertEqual([k for k in pins if pins[k] != fresh['sha256'][k]], ['agent'])

    def test_launcher(self):
        self.launch(interrupt=False)

    def test_interrupt_while_armed(self):
        self.launch(interrupt=True)

    def launch(self, interrupt):
        model = ram.Model()
        self.addCleanup(model.doCleanups)
        with patch.object(ram, 'ZIP', KIT):
            model.setUp()
        agent = b'\n'.join(l for l in ram.AGENT.splitlines() if b'GROUP3' not in l)
        model.files['agent'] = agent.replace(b'"extra_changes":1', b'"extra_changes":0').replace(
            b'sleep 0.6', b"""printf 'VOICE 2 TALK_WAIT_NAME\\nVOICE 3 TALK_STOP\\n' > "$d/voice"
sleep 0.6""") + b'\n'
        if interrupt:
            model.files['agent'] = model.files['agent'].replace(b'sleep 0.6', b'sleep 12')
        model.repin()
        a = model.a
        a['connection'] = lambda host: model.ssh
        a['files_for_trial'] = lambda: model.files
        (a['HOME']/'xiaozhi_test.json').write_text(json.dumps(dict(uuid='test', mac='test')))
        ws = dict(url='wss://example.invalid', token='fixture')
        (a['HOME']/'xiaozhi_response.json').write_text(json.dumps(dict(websocket=ws)))
        remote = a['remote']
        sent = []

        def checked(ssh, script, data=b''):
            if data.startswith(b'{'):
                sent.append(json.loads(data))
            return remote(ssh, script, data)

        a['remote'] = checked
        if interrupt:
            watch = a['watch']

            def cancel(ssh, run, files, display, stop=False):
                if not stop:
                    model.wait(lambda: (model.d/'agent.owner').exists())
                    raise KeyboardInterrupt
                return watch(ssh, run, files, display, stop)

            a['watch'] = cancel
        self.addCleanup(os.umask, os.umask(0o077))
        with patch.object(sys, 'argv', [str(KIT)]), redirect_stdout(io.StringIO()) as out, \
                patch.object(a['secrets'], 'token_hex', side_effect=lambda n: '1' * (2*n) if n == 12 else os.urandom(n).hex()):
            a['main']()
        self.assertEqual(sent, [dict(ws, mac='test', uuid='test', talk=True)])
        self.assertEqual((model.root/'calls').read_text().split(), ['stop', 'start'])
        if interrupt:
            self.assertNotIn('RAM_TRIAL_SAVED', out.getvalue())
            markers = ('RAM_OBSERVATION_SAVED', 'Останавливаю Джейкоба')
        else:
            markers = ('TALK_WAIT_NAME', 'TALK_STOP', 'RAM_TRIAL_SAVED turns=2')
        for marker in (*markers, 'STOCK_RESTORE=confirmed', 'PHONE_COPY_VERIFIED files=15'):
            self.assertIn(marker, out.getvalue())
        self.assertNotIn('fixture', out.getvalue())
        self.assertEqual(model.snapshot(), model.flash)
