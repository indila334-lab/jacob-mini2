"""Only the registration delta. Substitute all device paths and the start target."""
import unittest
import test_keep_duo as model
from natural.keep import audit as a, boot
RELEASE = a.RELEASE


class Registration(unittest.TestCase):
    def setUp(self):
        sim = self.sim = model.Stage()
        sim.setUp()
        self.addCleanup(sim.doCleanups)
        self.entry = sim.root/'etc/init.d/S99zzjacob'
        self.idfile = sim.root/'proc/sys/kernel/random/boot_id'
        self.idfile.write_text('a'*36+'\n')
        (sim.root/'proc/121/stat').write_text('1 '*22)
        self.rc = self.entry.with_name('rcS')
        (sim.root/'etc/inittab').write_text('::sysinit:'+str(self.rc)+'\n')
        self.rc.chmod(0o700)
        self.rcpin = a.digest(self.rc.read_bytes())
        q = self.entry.with_name('S99quasar')
        q.touch(mode=0o700)
        sim.dest.mkdir(mode=0o700)
        self.stub = sim.dest/'restore.sh'
        self.trace = sim.dest/'called'
        self.stub.write_text(f'case "$1" in check) [ -f DISABLED ] && echo CHECKED_DISABLED;; start) touch {self.trace};; esac\n')

    def cmd(self, option):
        def sub(s):
            return self.sim.translate(s).replace(boot.RESTORE, a.digest(self.stub.read_bytes())).replace(
                boot.RCS, self.rcpin).replace(RELEASE, a.RELEASE)
        script = sub(boot.command('--'+option)).replace(a.digest(boot.SERVICE.encode()),a.digest(sub(boot.SERVICE).encode()))
        return self.sim.execute(script)

    def test_only_future(self):
        self.assertIn(b'NEXT_BOOT',self.cmd('enable'))
        self.assertEqual(self.cmd('enable'),b'BOOT=NEXT_BOOT\n')
        self.sim.execute(str(self.entry)+' start')
        self.assertFalse(self.trace.exists())
        self.idfile.write_text('b'*36+'\n')
        self.assertEqual(self.cmd('status'),b'BOOT=ENABLED\n')
        self.sim.execute(str(self.entry)+' start')
        self.assertTrue(self.trace.exists())

    def test_disabled(self):
        self.cmd('enable')
        self.assertIn(b'BLOCKED',self.cmd('disable'))
        self.idfile.write_text('c'*36+'\n')
        self.assertIn(b'BLOCKED',self.cmd('enable'))
        self.sim.execute(str(self.entry)+' start')
        self.assertFalse(self.trace.exists())

    def test_other(self):
        self.entry.write_text('keep')
        with self.assertRaisesRegex(SystemExit,'DEVICE_72'):
            self.cmd('enable')
        self.assertEqual(self.entry.read_text(),'keep')

    def test_changed_init(self):
        self.rc.write_text('changed')
        with self.assertRaisesRegex(SystemExit,'DEVICE_75'):
            self.cmd('enable')
        self.assertFalse(self.entry.exists())

    def test_failure(self):
        self.stub.write_text('exit 1\n')
        with self.assertRaisesRegex(SystemExit,'DEVICE_85'):
            self.cmd('enable')
        self.assertFalse(self.entry.exists())
        self.assertTrue((self.sim.dest/'DISABLED').exists())

    def test_phone_report(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        for mode, expected in (('--enable','NEXT_BOOT'),('--status','NEXT_BOOT'),('--disable','BLOCKED')):
            report = self.cmd(mode[2:])
            buf = io.StringIO()
            with patch.object(a,'remote',return_value=report), patch('sys.argv',['boot',mode]), redirect_stdout(buf):
                boot.main()
            self.assertEqual(buf.getvalue().splitlines()[-1], 'BOOT='+expected)
            self.assertNotIn('NEXT_START_DISABLED',buf.getvalue())
