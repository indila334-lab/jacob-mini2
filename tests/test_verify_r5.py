import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recovery import verify_r5 as v
from recovery.build_phone import build


class VerifyR5(unittest.TestCase):
    def test_exact_archive_writer_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / 'installer.py'
            script.write_text(build('r5'))
            ns = {'__name__': 'offline', '__file__': str(script)}
            exec(compile(script.read_bytes(), str(script), 'exec'), ns)
            ns['STORE'] = root / 'jacob-working/r5'
            files = {f: ('offline:'+f).encode() for f in v.R5_DEVICE}
            files['SHA256SUMS'] = ns['checksums'](files)
            release = ns['sha'](files['SHA256SUMS'])
            run = 'a' * 24
            receipt = [f'release={release}', f'run={run}', 'go=0', 'exit=0', 'restore=confirmed']
            for n in (1, 2, 3):
                receipt.extend(['JACOB_DIALOGUE_SOURCE_RELEASE_ACK', f'JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED={n}'])
            receipt.append('JACOB_DIALOGUE_TURNS_COMPLETED=3')
            folder = ns['prepare'](files, run)
            (folder/'phases.txt').write_text('JACOB_DIALOGUE_TURN=1')
            with contextlib.redirect_stdout(io.StringIO()):
                ns['finish'](folder, files, run, '\n'.join(receipt))
            with self.assertRaises(SystemExit):
                v.find_r5(root)
            with patch.object(v, 'R5_RELEASE', release):
                folder, receipt = v.find_r5(root)
                self.assertEqual(receipt['files'], 12)
                (folder / 'controller.sh').write_text('damage')
                with self.assertRaises(SystemExit):
                    v.find_r5(root)

    def test_owner_release_cannot_drift(self):
        import json
        from recovery.build_phone import HERE
        root = HERE / 'baselines/r5'
        info = json.loads((root / 'receipt.json').read_text())
        version = build('r5').encode()
        self.assertEqual(v.digest(version), v.R5_INSTALLER)
        ns = {'__name__': 'offline'}
        exec(compile(version, 'install.py', 'exec'), ns)
        pins = {'bin/'+name: data[1] for name, data in ns['PINS'].items()}
        pins.update({name+'.sh': v.digest(ns[name.upper()].encode()) for name in ('controller','guardian')})
        manifest = ''.join(f'{pin}  {name}\n' for name,pin in sorted(pins.items())).encode()
        self.assertEqual(manifest, (root / 'SHA256SUMS').read_bytes())
        self.assertEqual(v.digest(manifest), v.R5_RELEASE)
        self.assertEqual(info['release'], v.R5_RELEASE)
        self.assertEqual(info['manifest_sha256'], '07fadcdc05b20d61f035337ace7f2ac77821dcb0a6cee20fd45fe4130d8059db')
        self.assertEqual(info['result_sha256'], 'a155b8eb99b86a60dfbb77f8ee01cfb247f51e874b25846c1e794acea4ceae8b')
