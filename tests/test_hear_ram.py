"""First-text labels in the isolated model. No real home or voice services."""
from contextlib import redirect_stdout
import io
import json
import sys
import unittest
from unittest.mock import patch
import zipfile

import test_switch6 as fixture
from natural.ram import build

KIT = fixture.ROOT/'termux/Jacob-Hear-RAM.zip'
CUE = fixture.ROOT/'termux/Jacob-Cue-RAM.zip'


class Hear(unittest.TestCase):
    def test_inventory(self):
        info = json.loads((fixture.ROOT/'hear-ram-release.json').read_text())
        self.assertEqual(info['termux_zip_sha256'], build.sha(KIT.read_bytes()))
        self.assertEqual(info['source_zip_sha256'], build.sha(CUE.read_bytes()))
        self.assertFalse(info['hardware_verified'])
        self.assertEqual(info['flash_kib'], 0)
        with zipfile.ZipFile(KIT) as z, zipfile.ZipFile(CUE) as old:
            items = {name:z.read(name) for name in z.namelist()}
            self.assertEqual(items.pop('SHA256SUMS'), build.manifest(items))
            _, base, _ = build.unpack(old.read('__main__.py'))
            _, pins, sums = build.unpack(items['__main__.py'])
            self.assertEqual(pins,info['sha256'])
            self.assertEqual(sums,items['DEVICE.sha256'])
            self.assertEqual(set(base),set(pins))
            self.assertEqual([k for k in base if base[k]!=pins[k]],['agent'])
            for k in ('wait_phone.py','handoff.py','group_light.py','light_map.py'):
                self.assertEqual(items[k],old.read(k))

    def test_cancel_reports_reason_without_dispatch(self):
        case = fixture.Chandelier()
        self.addCleanup(case.doCleanups)
        with patch.object(fixture, 'ZIP', KIT):
            case.setUp()
        model = case.model
        model.files['agent'] = model.files['agent'].replace(b'REQUEST_ON',b'REQUEST_CANCEL').replace(
            b'sleep 0.6',b"""printf 'VOICE 4 RECOGNIZED\\nVOICE 5 HEARD_LAMP\\n' > "$d/voice"
sleep 0.6""")
        model.repin()
        with patch.object(case.a['secrets'],'token_hex',side_effect=lambda n:'1'*(n*2)):
            for args in (['--trial'],['--resume',model.run_id]):
                with patch.object(sys,'argv',[str(KIT),*args]),redirect_stdout(io.StringIO()) as out:
                    case.a['cue_main']()
                text = out.getvalue()
                self.assertIn('HEARD_LAMP',text)
                self.assertIn('STOCK_RESTORE=confirmed',text)
                self.assertNotIn('LIGHT_SEEN',text)
                self.assertNotIn('HANDOFF',text)
                self.assertEqual(case.posts,[])
                self.assertEqual(model.snapshot(),model.flash)
