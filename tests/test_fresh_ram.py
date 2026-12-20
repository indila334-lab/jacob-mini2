"""Fresh release inventory and isolated ARM-to-phone handoff. No external devices."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from natural.ram import build
import test_switch6 as fixture

KIT = fixture.ROOT/'termux/Jacob-Fresh-RAM.zip'
QEMU = os.environ.get('JACOB_TEST_QEMU')


class Fresh(unittest.TestCase):
    def test_inventory(self):
        info = json.loads((fixture.ROOT/'fresh-ram-release.json').read_text())
        self.assertEqual(info['termux_zip_sha256'], build.sha(KIT.read_bytes()))
        self.assertFalse(info['hardware_verified'])
        self.assertEqual(info['flash_kib'], 0)
        old = KIT.with_name('Jacob-Hear-RAM.zip')
        self.assertEqual(info['source_zip_sha256'], build.sha(old.read_bytes()))
        with zipfile.ZipFile(KIT) as z, zipfile.ZipFile(old) as previous:
            items = {name: z.read(name) for name in z.namelist()}
            self.assertEqual(items.pop('SHA256SUMS'), build.manifest(items))
            _, base, _ = build.unpack(previous.read('__main__.py'))
            _, pins, sums = build.unpack(items['__main__.py'])
            self.assertEqual(sums, items['DEVICE.sha256'])
            self.assertEqual(build.sha(sums), info['release'])
            self.assertEqual(pins, info['sha256'])
            self.assertEqual(set(base), set(pins))
            self.assertEqual([k for k in base if base[k] != pins[k]], ['agent'])
            for k in ('wait_phone.py', 'handoff.py', 'light_map.py', 'group_light.py'):
                self.assertEqual(items[k], previous.read(k))


@unittest.skipUnless(QEMU, 'set JACOB_TEST_QEMU to run the ARM phone model')
class FreshPhone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.binary = Path(temp.name)/'test.arm'
        overlay = Path(temp.name)/'overlay.json'
        overlay.write_text(json.dumps({'Replace': {
            str(fixture.ROOT/'fresh_agent_test.go'): str(Path(__file__).resolve().parent/'replay/fresh_agent_test.go')
        }}))
        subprocess.run(['go', 'test', '-overlay', str(overlay), '-c', '-o', str(cls.binary), '.'],
                       cwd=fixture.ROOT, check=True, env=dict(os.environ, GOARCH='arm', GOARM='7',
                       GOOS='linux', CGO_ENABLED='0', GOWORK='off'))

    def exercise(self, scenario):
        case = fixture.Chandelier()
        case.config_keys = case.config_keys | {'fresh_chandelier'}
        self.addCleanup(case.doCleanups)
        with patch.object(fixture, 'ZIP', KIT):
            case.setUp()
        model = case.model
        model.files['agent'] = f"""#!/bin/sh
export FIXTURE_CASE={scenario} FIXTURE_DIR="$2" FIXTURE_RUN="$3" FIXTURE_RELEASE="$4"
exec {shlex.quote(QEMU)} {shlex.quote(str(self.binary))} -test.run '^TestPhoneFreshFixture$'
""".encode()
        model.repin()
        real_sleep = time.sleep

        def pause(seconds):
            if scenario == 'interrupt' and seconds == 3:
                raise KeyboardInterrupt
            real_sleep(seconds)

        with patch.object(case.a['secrets'], 'token_hex', side_effect=lambda n:'1'*(n*2)), \
                patch('time.sleep', side_effect=pause):
            for args in (['--trial'], ['--resume', model.run_id]):
                with patch.object(sys, 'argv', [str(KIT), *args]), redirect_stdout(io.StringIO()) as log:
                    case.a['cue_main']()
                text = log.getvalue()
                self.assertIn('STOCK_RESTORE=confirmed', text)
                self.assertIn('PHONE_COPY_VERIFIED files=15', text)
                self.assertNotIn('private', text)
                self.assertEqual(case.posts, [True] if scenario == 'success' else [])
                self.assertEqual(model.snapshot(), model.flash)
                if args[0] == '--resume':
                    self.assertNotIn('HANDOFF ·', text)
                    continue
                self.assertEqual(text.count('FRESH_QUESTION'), 1)
                self.assertIn('SOCKET_CLOSED', text)
                if scenario == 'success':
                    self.assertIn('Подтверждено 3/3', text)
                    self.assertLess(text.index('STOCK_RESTORE=confirmed'), text.index('HANDOFF ·'))
                    self.assertRegex(text, r'HANDOFF_DELAY .* 1[0-9]\.\d+ с')
                elif scenario == 'interrupt':
                    self.assertIn('Остановлено.', text)
                elif scenario == 'ambiguous':
                    self.assertIn('HEARD_LAMP', text)
                else:
                    self.assertIn('RAM_OBSERVATION_SAVED', text)

    def test_success(self):
        self.exercise('success')

    def test_second_disconnect(self):
        self.exercise('offline')

    def test_ambiguous(self):
        self.exercise('ambiguous')

    def test_interrupt(self):
        self.exercise('interrupt')
