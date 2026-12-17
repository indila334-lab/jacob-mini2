"""Cue ZIP on the Switch6 host model, without any real mic, account or lights."""
from contextlib import redirect_stdout
import io
import json
import sys
import time
import unittest
from unittest.mock import patch
import zipfile

import test_switch6 as fixture
from natural.ram import build


ROOT = fixture.ROOT
KIT = ROOT/'termux/Jacob-Cue-RAM.zip'


class Cue(unittest.TestCase):
    def test_inventory(self):
        info = json.loads((ROOT/'cue-ram-release.json').read_text())
        self.assertEqual(build.sha(KIT.read_bytes()), info['termux_zip_sha256'])
        self.assertFalse(info['hardware_verified'])
        self.assertEqual(info['flash_kib'], 0)
        with zipfile.ZipFile(KIT) as z, zipfile.ZipFile(ROOT/'termux/Jacob-Switch6-RAM.zip') as base:
            items = {k:z.read(k) for k in z.namelist()}
            self.assertEqual(items.pop('SHA256SUMS'), build.manifest(items))
            _, old, _ = build.unpack(base.read('__main__.py'))
            _, new, sums = build.unpack(items['__main__.py'])
            self.assertEqual(new, info['sha256'])
            self.assertEqual(items['DEVICE.sha256'], sums)
            self.assertEqual(set(old), set(new))
            self.assertEqual([k for k in old if old[k] != new[k]], ['capture'])
            for k in ('group_light.py', 'handoff.py', 'light_map.py', 'source/natural/capture.rs'):
                self.assertEqual(items[k], base.read(k))
            self.assertEqual(items['source/natural/cue.rs'], (ROOT/'cue.rs').read_bytes())

    def run_trial(self, interrupt):
        case = fixture.Chandelier()
        self.addCleanup(case.doCleanups)
        with patch.object(fixture, 'ZIP', KIT):
            case.setUp()
        now = 0
        real_sleep = time.sleep

        def pause(seconds):
            nonlocal now
            if seconds < 2:
                return real_sleep(seconds)
            if interrupt and now + seconds >= 5:
                raise KeyboardInterrupt
            now += seconds

        import wait_phone
        self.assertEqual(wait_phone.WAIT, 10)
        output = io.StringIO()
        with patch.object(wait_phone, 'clock', lambda:now), patch('time.sleep', side_effect=pause), \
                patch.object(case.a['secrets'], 'token_hex', side_effect=lambda n:'1'*(n*2)), \
                redirect_stdout(output):
            with patch.object(sys, 'argv', [str(KIT), '--trial']):
                case.a['cue_main']()
            with patch.object(sys, 'argv', [str(KIT), '--resume', case.model.run_id]):
                case.a['cue_main']()
        self.assertEqual(case.model.flash, case.model.snapshot())
        self.assertEqual(case.posts, [] if interrupt else [True])
        text = output.getvalue()
        self.assertIn('STOCK_RESTORE=confirmed', text)
        self.assertIn('PHONE_COPY_VERIFIED files=15', text)
        self.assertIn('Остановлено.' if interrupt else '10.000 с.', text)

    def test_single_command(self):
        self.run_trial(False)

    def test_cancel(self):
        self.run_trial(True)
