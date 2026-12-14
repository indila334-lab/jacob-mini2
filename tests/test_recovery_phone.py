"""Offline-only. All paths, hardware, binaries and transport are isolated fixtures."""
import hashlib
import io
from contextlib import redirect_stdout
import time
import os
from unittest.mock import patch
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

from recovery.build_phone import build, PLAYER


def load(source, path):
    path.write_text(source)
    namespace = {'__name__': 'offline', '__file__': str(path)}
    exec(compile(source, str(path), 'exec'), namespace)
    return namespace


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.program = root / 'install.py'
        self.app = load(build(), self.program)
        self.app['HOME'] = root
        self.app['STORE'] = root / 'jacob-working/r4diag'

    def test_exact_components_and_no_history(self):
        app = self.app
        self.assertEqual(sum(p[0] for p in app['PINS'].values()), 9775364)
        self.assertEqual(app['PINS'][app['PCM']][1], PLAYER)
        for token in ['guard-selftest', 'conversation-trial-v2', '937407f7', 'v2-binaries-r4/',
                      'launch-one-turn-armhf', 'yes_r5_multiturn', 'R5_FIXTURE']:
            self.assertNotIn(token, self.program.read_text())
        self.assertIn('yes_two_turns', app['CONTROLLER'])
        self.assertEqual(app['PINS']['jacob_followup_capture'][1],
                         '76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6')
        self.assertNotIn('low_tmpfs', app['CONTROLLER'])
        self.assertNotIn('VOLUME_GATE', app['CONTROLLER'])
        self.assertIn('yes_r5_multiturn', build('r5'))
        with self.assertRaises(SystemExit):
            app['require_baseline']()

    def test_zip_inner_pin_and_abi(self):
        a = self.app
        elf = bytearray(52)
        elf[:6] = b'\x7fELF\x01\x01'
        elf[18] = 40
        elf[39] = 5
        elf[37] = 4
        def put():
            with zipfile.ZipFile(self.root / 'Jacob-R4diag-PCM-verified.zip', 'w') as z:
                z.writestr('folder/pcm-output-r4-buffered-armhf', elf)
        put()
        with self.assertRaises(SystemExit):
            a['component'](a['PCM'], self.root)
        a['PINS'][a['PCM']] = (len(elf), a['sha'](elf))
        self.assertEqual(a['component'](a['PCM'], self.root), elf)
        elf[37] = 0
        put()
        a['PINS'][a['PCM']] = (len(elf), a['sha'](elf))
        with self.assertRaises(SystemExit):
            a['component'](a['PCM'], self.root)

    def test_invalid_receipts(self):
        classify = self.app['classify']
        for bad in ('', 'release=x\nrun=y\ngo=1\nexit=0\nrestore=confirmed',
                    'release=x\nrun=y\ngo=0\nexit=0\nrestore=failed'):
            with self.assertRaises(SystemExit):
                classify(bad, 'y', 'x', 2)
        header = 'release=x\nrun=y\ngo=0\nexit=0\nrestore=confirmed\n'
        self.assertFalse(classify(header, 'y', 'x', 2))
        self.assertFalse(classify(header + 'JACOB_DIALOGUE_TURNS_COMPLETED=2', 'y', 'x', 2))
        with self.assertRaises(SystemExit):
            classify(header, 'z', 'x', 2)

    def fixture(self, exit_code=0, log=True, profile='r4diag', quiet=False):
        root = self.root
        for d in ['data/opt', 'shm', 'stock', 'tools', 'elf']:
            (root / d).mkdir(parents=True, exist_ok=True)
        for name, value in [('gpio', '1'), ('alsa', 'closed'), ('running', 'yes'),
                            ('stock/quasar.cfg', 'factory'), ('stock/.leon-voice-stock.cfg', 'factory'),
                            ('stock/.leon-voice-stock.sha256', hashlib.sha256(b'factory').hexdigest())]:
            (root / name).write_text(value)
        def tool(name, body):
            path = root / name
            path.write_text('#!/bin/sh\n' + body + '\n')
            path.chmod(0o700)
        tool('stock/q', f'''case "$1" in
 stop) rm {root}/running ;;
 start) touch {root}/running ;;
esac''')
        tool('tools/uname', 'echo armv7l')
        tool('tools/pidof', f'test -e {root}/running')
        tool('tools/ssh', f'export PATH={root}/tools:$PATH\nexec sh -c "$1"')
        text = build(profile)
        if quiet:
            # Replay only the phone/controller boundary. No simulated test proves audibility.
            tool('tools/df', 'echo fs 25600 20000 5600 78% /data')
            tool('tools/memory', f'''if [ -f {root}/running ]; then echo "MemAvailable: 18568 kB"
else echo "MemAvailable: 30500 kB"; fi''')
            text = text.replace("awk '/^MemAvailable:/ {print $2}' /proc/meminfo",
                                "memory_sample | awk '/^MemAvailable:/ {print $2}'")
            (root / 'tools/memory').rename(root / 'tools/memory_sample')
        turns = 2 if profile == 'r4diag' else 3
        events = ['echo JACOB_STREAM_ARMED']
        for n in range(1, turns+1):
            if turns == 3:
                events += [f'echo JACOB_DIALOGUE_TURN={n}',
                           f'echo ready > "${{2%/*}}/v2-dialogue-trial-r5/ready-turn-{n}"', 'sleep 0.6']
            if quiet and n == 2:
                events += ['echo JACOB_FOLLOWUP_LISTENING_READY',
                           'echo JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE',
                           'echo JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=5 INPUT_NUMERIC_PEAK=39']
            events += ['echo JACOB_DIALOGUE_SOURCE_RELEASE_ACK', f'echo JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED={n}']
        events += [f'echo JACOB_DIALOGUE_TURNS_COMPLETED={turns}']
        for name in self.app['PINS']:
            body = 'sleep 2\n' + '\n'.join(events) + f'\nexit {exit_code}' if name == self.app['GO'] else 'exit 1'
            tool('elf/' + name, body)
            pin = self.app['PINS'][name][1]
            if name == self.app['GO'] and turns == 3:
                pin = '8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716'
            text = text.replace(pin, hashlib.sha256((root / 'elf' / name).read_bytes()).hexdigest())
        if not log:
            text = text.replace('controller_log_target="$d/controller.log"', 'controller_log_target=/dev/null')
        for src, dst in [('/data/opt', 'data/opt'), ('/dev/shm', 'shm'),
                         ('/system/vendor/quasar', 'stock'), ('/sys/class/gpio/gpio414/value', 'gpio'),
                         ('/proc/asound/card0/pcm0p/sub0/status', 'alsa')]:
            text = text.replace(src, str(root / dst))
        a = self.app = load(text, self.program)
        a['HOME'] = root
        a['STORE'] = root / 'jacob-working' / profile
        a['component'] = lambda name, source: (source / name).read_bytes()
        files = a['payload'](root / 'elf')
        run = 'a' * 24
        ssh = [str(root / 'tools/ssh')]
        release = a['ROOT'] + '/' + a['sha'](files['SHA256SUMS'])
        a['install'](ssh, files, release, run)
        return a, files, run, ssh, release

    def trial(self, **kw):
        a, files, run, ssh, release = self.fixture(**kw)
        a['install'](ssh, files, release, run)
        stage = str(self.root / 'shm/jacob-frontend.') + run
        folder = a['prepare'](files, run)
        opt = 'yes_two_turns' if a['TURNS'] == 2 else 'yes_r5_multiturn'
        result = a['remote'](ssh, f'''
mkdir {stage}
ln -s {release}/bin {stage}/v2-binaries-{a['PROFILE']}
JACOB_DIALOGUE_OPTIN={opt} sh {release}/controller.sh launch {stage} {release}''', b'{"test":"offline-only"}')
        self.assertIn('JACOB_V2_CONTROLLER=detached', result)
        return a['monitor'](ssh, run, files, folder)

    def test_clean_install_reuse_and_archive(self):
        self.assertEqual(self.trial(), 0)
        self.assertTrue((self.root / 'running').exists())
        self.app['require_baseline']()
        folder, = self.app['STORE'].glob('baseline-*')
        subprocess.run(['sha256sum', '-c', 'MANIFEST.sha256'], cwd=folder, check=True, capture_output=True)
        self.assertFalse(list(self.root.rglob('client.json')))
        self.assertFalse(list(folder.rglob('*.log')))
        (folder / 'bin/jacob_stream_capture').write_bytes(b'damaged')
        with self.assertRaises(SystemExit):
            self.app['require_baseline']()

    def test_quiet_followup_does_not_veto_success(self):
        self.assertEqual(self.trial(quiet=True), 0)
        baseline, = self.app['STORE'].glob('baseline-*')
        result = (baseline / 'result.json').read_text()
        self.assertIn('JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=2', result)
        self.assertNotIn('INPUT_NUMERIC', result)

    def test_unavailable_log_preserves_result_only(self):
        self.assertEqual(self.trial(log=False), 3)
        self.assertTrue(list(self.app['STORE'].glob('observed-*')))
        self.assertFalse(list(self.app['STORE'].glob('baseline-*')))

    def test_go_failure_restores_without_acceptance(self):
        with self.assertRaisesRegex(SystemExit, 'Испытание не принято'):
            self.trial(exit_code=7)
        self.assertTrue((self.root / 'running').exists())
        self.assertFalse(list(self.app['STORE'].glob('baseline-*')))

    def test_termux_command_with_fixture_transport(self):
        a, _, _, ssh, _ = self.fixture()
        (self.root / 'elf').rename(self.root / 'jacob-recovery-r4diag')
        (self.root / 'xiaozhi_test.json').write_text('{"mac":"offline","uuid":"fixture"}')
        (self.root / 'xiaozhi_response.json').write_text(
            '{"websocket":{"url":"wss://fixture.invalid","token":"never-archive"}}')
        (self.root / 'jacob-r4diag').mkdir()
        (self.root / 'jacob-r4diag/r4diag-phone.sh').write_text('-p 2222 root@192.0.2.1 dummy')
        (self.root / 'alice-mini2-phone').touch()
        self.assertIn('-oStrictHostKeyChecking=yes', a['connection'](None))
        self.assertEqual(a['connection'](None)[-1], 'root@192.0.2.1')
        a['connection'] = lambda host: ssh
        mask = os.umask(0o077)
        try:
            with patch('sys.argv', [str(self.program), '--live']):
                self.assertEqual(a['main'](), 0)
        finally:
            os.umask(mask)
        folder, = a['STORE'].glob('baseline-*')
        for path in folder.rglob('*'):
            if path.is_file():
                self.assertNotIn(b'never-archive', path.read_bytes())

    def test_r5_isolated_three_turn_archive(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(self.trial(profile='r5'), 0)
        prompts = [line for line in output.getvalue().splitlines() if line.startswith(('Говорите', 'Вопрос'))]
        self.assertEqual(len(prompts), 3)
        self.assertTrue(prompts[1].startswith('Вопрос 2'))
        self.assertTrue(prompts[2].startswith('Вопрос 3'))
        archive, = self.app['STORE'].glob('baseline-*')
        self.assertIn('JACOB_DIALOGUE_TURN=3', (archive / 'phases.txt').read_text())
        self.assertIn('  phases.txt', (archive / 'MANIFEST.sha256').read_text())
        subprocess.run(['sha256sum', '-c', 'MANIFEST.sha256'], cwd=archive, check=True, capture_output=True)
        self.assertEqual(self.app['STORE'].name, 'r5')
        self.assertFalse((self.root / 'data/opt/jacob-r4diag').exists())

    def test_r5_live_command_without_legacy_files(self):
        a, _, _, ssh, _ = self.fixture(profile='r5')
        base = self.root / 'elf'
        # Fixture stand-ins for the verified archive and embedded client.
        a['r5_source'] = lambda: base
        a['r5_client'] = lambda: (base / a['GO']).read_bytes()
        a['connection'] = lambda host: ssh
        a['config'] = lambda: b'{"test":"offline-only"}'
        mask = os.umask(0o077)
        try:
            with patch('sys.argv', [str(self.program), '--live']):
                self.assertEqual(a['main'](), 0)
        finally:
            os.umask(mask)
        folder, = a['STORE'].glob('baseline-*')
        self.assertIn('"required_turns": 3', (folder / 'result.json').read_text())
        self.assertTrue((self.root / 'running').exists())

    def test_guardian_after_controller_loss(self):
        a, files, run, ssh, release = self.fixture()
        trial = self.root / 'shm' / ('jacob-frontend.' + run) / 'v2-dialogue-trial-r4diag'
        trial.mkdir(parents=True)
        lock = self.root / 'shm/jacob-independent-capture.lock'
        lock.mkdir()
        (lock / 'owner').write_text(run)
        (trial / 'stock-stop-attempted').touch()
        (trial / 'client.json').touch()
        (self.root / 'running').unlink()
        with subprocess.Popen(['sleep', '15']) as owner:
            try:
                ticks = Path(f'/proc/{owner.pid}/stat').read_text().split()[21]
                command = f'sh {release}/guardian.sh watch {trial} {owner.pid} {ticks} 20'
                with subprocess.Popen(ssh + [command]) as guard:
                    for _ in range(100):
                        if (trial / 'guardian-armed').exists():
                            break
                        time.sleep(.02)
                    owner.terminate()
                    owner.wait()
                    self.assertEqual(guard.wait(timeout=10), 0)
            finally:
                if owner.poll() is None:
                    owner.terminate()
        self.assertTrue((trial / 'guardian-result').read_text().startswith('GUARDIAN_STOCK_RESTORED=confirmed'))
        self.assertTrue((self.root / 'running').exists())
        self.assertFalse((trial / 'client.json').exists())
        self.assertFalse(lock.exists())
        self.assertFalse((trial / 'restored').exists())

    def test_resume_from_persistent_receipt(self):
        a, files, run, ssh, release = self.fixture()
        folder = a['prepare'](files, run)
        receipt = Path(release).parent / 'results' / run
        receipt.write_text(f'release={Path(release).name}\nrun={run}\ngo=0\nexit=0\nrestore=confirmed\n')
        self.assertEqual(a['monitor'](ssh, run, files, folder), 3)
        self.assertTrue((a['STORE'] / ('observed-' + run) / 'result.json').is_file())

    def test_mute_and_low_space(self):
        a, files, run, ssh, release = self.fixture()
        stage = str(self.root / 'shm/jacob-frontend.') + run
        (self.root / 'gpio').write_text('0')
        with self.assertRaises(SystemExit):
            a['remote'](ssh, f'mkdir {stage}; ln -s {release}/bin {stage}/v2-binaries-r4diag; '
                        f'JACOB_DIALOGUE_OPTIN=yes_two_turns sh {release}/controller.sh launch {stage} {release}')
        self.assertTrue((self.root / 'running').exists())
        self.assertFalse((Path(stage) / 'v2-dialogue-trial-r4diag').exists())
        df = self.root / 'tools/df'
        df.write_text('#!/bin/sh\necho fs 1000 999 1 99% /data\n')
        df.chmod(0o700)
        with self.assertRaises(SystemExit):
            a['install'](ssh, files, release + 'b', run)
        self.assertFalse(Path(release + 'b').exists())

    def test_reject_modified_install(self):
        a, files, run, ssh, release = self.fixture()
        (Path(release) / 'guardian.sh').write_bytes(b'changed')
        with self.assertRaises(SystemExit):
            a['install'](ssh, files, release, run)
        self.assertTrue((self.root / 'running').exists())


if __name__ == '__main__':
    unittest.main()
