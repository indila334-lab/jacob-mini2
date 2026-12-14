"""Offline R4diag receipt binding, R5 packaged ELF, and safe observation tests."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest

from recovery.build_phone import HERE, build


def program(profile, path):
    path.write_text(build(profile))
    module = {'__name__': 'offline', '__file__': str(path)}
    exec(compile(path.read_bytes(), str(path), 'exec'), module)
    return module


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = HERE / 'baselines/r4diag'
        self.receipt = json.loads((self.base / 'receipt.json').read_text())

    def test_device_release_reproducible(self):
        r4 = program('r4diag', self.root / 'install.py')
        self.assertEqual(self.receipt['installer_sha256'], r4['sha'](build().encode()))
        files = {'bin/' + name: pin[1] for name, pin in r4['PINS'].items()}
        for name in ('controller', 'guardian'):
            files[name + '.sh'] = r4['sha'](r4[name.upper()].encode())
        manifest = ''.join(f'{v}  {k}\n' for k, v in sorted(files.items())).encode()
        self.assertEqual((self.base / 'SHA256SUMS').read_bytes(), manifest)
        self.assertEqual(self.receipt['release'], r4['sha'](manifest))
        self.assertEqual(self.receipt['release'], '55ef3042156515acd5b746bae90659b539292cfea09b374d8e71d7832d13dbde')

    def test_embedded_arm_and_no_r4_modification(self):
        app = program('r5', self.root / 'r5.py')
        self.assertEqual(app['BASE_RUN'], self.receipt['run'])
        self.assertEqual(app['BASE_RELEASE'], self.receipt['release'])
        data = app['r5_client']()
        self.assertEqual(len(data), 7536800)
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         '8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716')
        self.assertIn('JACOB_R5_MAX_TURNS=3', app['CONTROLLER'])
        self.assertNotIn('jacob-r4diag/', app['CONTROLLER'] + app['GUARDIAN'])
        self.assertEqual(app['ROOT'], '/data/opt/jacob-r5')
        app['R5_GZIP'] = b'AAAA'
        with self.assertRaises(SystemExit):
            app['r5_client']()

    def test_r4_to_r5_phone_handoff(self):
        # Synthetic archive made only in tmp; never use a real device ID or hardware result.
        r4 = program('r4diag', self.root / 'r4.py')
        r5 = program('r5', self.root / 'r5.py')
        r4['STORE'] = self.root / 'jacob-working/r4diag'
        r5['HOME'] = self.root
        with self.assertRaises(SystemExit):
            r5['r5_source']()
        r4['component'] = lambda name, src: b'fixture:' + name.encode()
        files = r4['payload'](self.root)
        digest = r4['sha'](files['SHA256SUMS'])
        run = 'f' * 24
        pending = r4['prepare'](files, run)
        observed = [f'release={digest}', f'run={run}', 'go=0', 'exit=0', 'restore=confirmed']
        for n in (1, 2):
            observed.extend(['JACOB_DIALOGUE_SOURCE_RELEASE_ACK', f'JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED={n}'])
        observed.append('JACOB_DIALOGUE_TURNS_COMPLETED=2')
        self.assertTrue(r4['finish'](pending, files, run, '\n'.join(observed)))
        r5['BASE_RUN'] = run
        with self.assertRaises(SystemExit):
            r5['r5_source']()
        r5['BASE_RELEASE'] = digest
        source = r5['r5_source']()
        r5['component'] = lambda name, src: (src / name).read_bytes()
        new = r5['r5_payload'](source)
        self.assertEqual(set(new), set(files))
        for name in r4['PINS']:
            key = 'bin/' + name
            if name == r4['GO']:
                self.assertNotEqual(new[key], files[key])
            else:
                self.assertEqual(new[key], files[key])
        self.assertEqual(source, r5['r5_source']())
        (source / r4['PCM']).write_bytes(b'changed')
        with self.assertRaises(SystemExit):
            r5['r5_source']()

    def test_eof_diagnostics_do_not_copy_private_data(self):
        app = program('r5', self.root / 'r5.py')
        d = self.root / 'session'
        d.mkdir()
        expected = ['JACOB_DIALOGUE_TURN=2', 'JACOB_FOLLOWUP_RAW_LISTEN_MEAN=5',
                    'JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=5 INPUT_NUMERIC_PEAK=39',
                    'JACOB_DIALOGUE_BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1', 'JACOB_V2_LAUNCHER_EXIT=1']
        (d / 'controller.log').write_text('\n'.join(expected + ['JACOB_DIALOGUE_STT=private',
                   'JACOB_DIALOGUE_STT_MS=7 private', 'JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=9 private']))
        app['r5_diagnostics'](['sh', '-c'], d.as_posix(), self.root)
        self.assertEqual((self.root / 'phases.txt').read_text().splitlines(), expected)
        self.assertFalse((self.root / 'result.json').exists())
