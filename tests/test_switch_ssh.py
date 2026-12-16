"""Opt-in OpenSSH / Dropbear integration. No owner keys, device or live trial."""
from contextlib import ExitStack, redirect_stdout
import hashlib
import io
import os
from pathlib import Path
import pwd
import shlex
import shutil
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_ready_fit as fit


DROPBEAR = os.environ.get('JACOB_TEST_DROPBEAR')
SWITCH2 = fit.HERE / 'termux' / 'Jacob-Switch2.zip'
SWITCH3 = fit.HERE / 'termux' / 'Jacob-Switch3.zip'
COMMAND_SHA = 'printf %s "$SSH_ORIGINAL_COMMAND" | sha256sum'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.wait()


@unittest.skipUnless(DROPBEAR and os.getuid() != 0, 'opt in with JACOB_TEST_DROPBEAR as a normal user')
class SwitchSSH(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        private = tempfile.TemporaryDirectory()
        cls.addClassCleanup(private.cleanup)
        keys = cls.keys = Path(private.name)
        cls.user = pwd.getpwuid(os.getuid()).pw_name
        cls.server = shutil.which(DROPBEAR)
        if not cls.server:
            raise RuntimeError('Dropbear executable not found')
        cls.server = str(Path(cls.server).resolve())

        def generate(*args):
            return subprocess.run(args, check=True, capture_output=True, timeout=10).stdout

        generate('ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', keys/'client')
        generate('dropbearkey', '-t', 'ed25519', '-f', keys/'host')
        public = generate('dropbearkey', '-y', '-f', keys/'host')
        host = next(line for line in public.splitlines() if line.startswith(b'ssh-ed25519 '))
        (keys/'known').write_bytes(b'jacob-test ' + host + b'\n')
        (keys/'authorized_keys').write_bytes((keys/'client.pub').read_bytes())
        (keys/'authorized_keys').chmod(0o600)

    def exchange(self, command, data=b'', forced=COMMAND_SHA + '; sha256sum'):
        # A single local socket in inetd mode. Each connection gets only our
        # disposable key and a forced command, even for the old failing ZIP.
        with ExitStack() as cleanup:
            def start(args, **kw):
                proc = cleanup.enter_context(subprocess.Popen(args, stderr=subprocess.PIPE, **kw))
                cleanup.callback(stop, proc)
                return proc

            listener = cleanup.enter_context(socket.socket())
            listener.bind(('127.0.0.1', 0))
            listener.settimeout(5)
            listener.listen(1)
            client = start([
                'ssh', '-F', '/dev/null', '-T', '-oBatchMode=yes', '-oIdentitiesOnly=yes',
                '-oIdentityAgent=none', '-oStrictHostKeyChecking=yes', '-oHostKeyAlias=jacob-test',
                '-oUserKnownHostsFile='+str(self.keys/'known'), '-oGlobalKnownHostsFile=/dev/null',
                '-p', str(listener.getsockname()[1]), '-i', self.keys/'client',
                self.user+'@127.0.0.1', command,
            ], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            conn, _ = listener.accept()
            listener.close()
            with conn:
                server = start([
                    self.server, '-i', '-E', '-s', '-w', '-j', '-k', '-D', '.', '-r', 'host',
                    '-c', forced,
                ], cwd=self.keys, stdin=conn, stdout=conn)
            out, err = client.communicate(data, timeout=30)
            log = server.communicate(timeout=10)[1]
            return client.returncode, out, err, log

    def check_transport(self, command, data=b''):
        # Never execute any of these commands. Check both byte streams by hash.
        code, out, err, _ = self.exchange(command, data)
        self.assertEqual(code, 0, err)
        self.assertEqual([line.split()[0].decode() for line in out.splitlines()],
                         [digest(command.encode()), digest(data)])

    def check_rejected(self, command):
        code, out, _, log = self.exchange(command)
        self.assertEqual(code, 255)
        self.assertEqual(out, b'')
        self.assertIn(b'String too long', log)

    def test_limit_and_old_switch_preflight(self):
        self.check_transport(':' + ' ' * 8999)
        self.check_rejected(':' + ' ' * 9000)
        old, _ = fit.ssh_requests(SWITCH2.with_name('Jacob-Switch.zip'), 0)[0]
        self.assertEqual(len(old.encode()), 9239)
        self.check_rejected(old)

    def test_switch2_actual_commands_and_stdin(self):
        self.check_installer_commands(SWITCH2, 286720)

    def test_switch3_actual_commands_and_stdin(self):
        self.check_installer_commands(SWITCH3, 256000)

    def check_installer_commands(self, release, expected):
        requests = fit.ssh_requests(release, 0)
        self.assertEqual([len(cmd.encode()) for cmd, _ in requests], [4569,5589,2171,3215,517,763])
        self.assertEqual(len(requests[1][1]), expected)
        for index, (cmd, data) in enumerate(requests):
            with self.subTest(step=index):
                self.check_transport(cmd, data)
        longest, payload = fit.ssh_requests(release, 1)[1]
        self.assertEqual(len(longest.encode()), 5761)
        self.check_transport(longest, payload)

    @unittest.skipUnless(fit.QEMU, 'needs qemu-arm')
    def test_install_and_reuse_in_temporary_tree(self):
        self.check_install(SWITCH2, 'SWITCH', 286720, 312)

    @unittest.skipUnless(fit.QEMU, 'needs qemu-arm')
    def test_switch3_install_and_reuse_in_temporary_tree(self):
        self.check_install(SWITCH3, 'SWITCH3', 256000, 292)

    def check_install(self, release, marker, payload, required):
        # Only the installer runs here, with paths redirected to the fixture,
        # a substitute player, a simulated df and the ARM helper under QEMU.
        device = fit.FitInstaller()
        self.addCleanup(device.doCleanups)
        with patch.object(fit, 'ZIP', release):
            device.setUp()
        fit.fake_space(device.root, 500)
        calls = []

        def install_over_ssh(argv, *, input, stdout, timeout):
            cmd = argv[-1]
            self.assertEqual(argv[:-1], device.ssh)
            self.assertIn(str(device.base), cmd)
            self.assertNotIn('manager.sh trial', cmd)
            calls.append(len(input))
            # Only dispatch the exact test script just generated by install().
            forced = (f'[ "$({COMMAND_SHA})" = "{digest(cmd.encode())}  -" ] || exit 99\n'
                      f'exec {shlex.quote(device.ssh[0])} "$SSH_ORIGINAL_COMMAND"')
            code, out, err, _ = self.exchange(cmd, input, forced)
            self.assertEqual(code, 0, err)
            return subprocess.CompletedProcess(argv, code, stdout=out)

        with patch.object(subprocess, 'run', install_over_ssh), redirect_stdout(io.StringIO()) as log:
            device.app['install'](device.ssh, device.files)
            device.app['install'](device.ssh, device.files)
        self.assertEqual(calls, [0,payload,0])
        self.assertIn(f'available_500_required_{required}', log.getvalue())
        self.assertIn('NATURAL_COMPACT=', log.getvalue())
        self.assertIn('NATURAL_REUSE=', log.getvalue())
        self.assertEqual(log.getvalue().count(marker+'_BINARIES_VERIFIED=2'), 2)
        self.assertEqual(fit.before(device.old), device.checkpoint)
        for name in device.meta['shared_files']:
            self.assertTrue((device.v/name).samefile(device.old/name))
        for name in ('enabled', 'active'):
            self.assertFalse((device.base/name).exists())
