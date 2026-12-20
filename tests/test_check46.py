import runpy
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

check = runpy.run_path(str(Path(__file__).resolve().parents[1]/'natural/termux/Jacob-Check46.py'))


class Check46(unittest.TestCase):
    def simulate(self, version):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for path in ['etc/init.d','data/opt','dev/shm','system/vendor/quasar','proc']:
                (d/path).mkdir(parents=True)
            (d/'etc/init.d/rcS').write_text('for i in /etc/init.d/S??*; do\n')
            (d/'proc/mounts').write_text('a / ext4 ro 0 0\nb '+tmp+'/data ubifs rw,noatime 0 0\n')
            if version:
                (d/'system/vendor/quasar/version_full').write_text(version+'\n')
            script = check['DEFAULT'].replace('/dev/shm',tmp+'/dev/shm')
            for name in ['etc','data','system','proc']:
                script = script.replace('/'+name+'/', tmp+'/'+name+'/')
            script = script.replace('*/'+tmp.lstrip('/')+'/etc/', '*/etc/')
            snapshot = {p:p.read_bytes() for p in d.rglob('*') if p.is_file()}
            data = subprocess.check_output(['sh','-c',script],stderr=subprocess.DEVNULL)
            self.assertEqual(snapshot, {p:p.read_bytes() for p in d.rglob('*') if p.is_file()})
            return check['clean'](data)

    def test_exact(self):
        r = self.simulate('0.369.1.46.4778262943.20261013.299')
        self.assertEqual((r['DATA_FS'],r['INIT_FS'],r['START_PATTERN']), ('RW','RO','SEEN'))
        self.assertEqual(r['SWITCH2'],'UNVERIFIED')
        self.assertTrue(r['DATA_KIB'].isdigit())

    def test_stop(self):
        self.assertEqual(self.simulate('0.369.1.46.different'),{'VERSION':'DIFFERENT'})
        self.assertEqual(self.simulate(''),{'VERSION':'UNKNOWN'})

    def test_invalid(self):
        for bad in (b'',b'VERSION=EXACT_46',b'VERSION=UNKNOWN\nX=X',b'VERSION=UNKNOWN\nVERSION=UNKNOWN'):
            with self.assertRaises(ValueError):
                check['clean'](bad)

    def test_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'alice-mini2-phone').touch()
            (d/'jacob-r4diag').mkdir()
            (d/'jacob-r4diag/r4diag-phone.sh').write_text('-p 2222 root@192.168.1.55 sh')
            argv=check['connection'](d)
            self.assertIn('-oStrictHostKeyChecking=yes',argv)
            self.assertEqual(shlex.split(argv[-1]),['sh','-c',check['DEFAULT']])

    def test_real_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for path in ('data','other/jacob-natural','etc/init.d','proc','system/vendor/quasar'):
                (d/path).mkdir(parents=True)
            (d/'data/opt').symlink_to(d/'other')
            (d/'system/vendor/quasar/version_full').write_text('0.369.1.46.4778262943.20261013.299')
            (d/'proc/mounts').write_text('dev / squashfs ro 0 0\ndev '+tmp+'/other ubifs rw,noatime 0 0\n')
            script=check['SPACE']
            for name in ('etc','data','system','proc'):
                script=script.replace('/'+name+'/',tmp+'/'+name+'/')
            data=subprocess.check_output(['sh','-c',script])
            self.assertNotIn(tmp.encode(),data)
            r=check['clean'](data,True)
            self.assertEqual((r['DATA_PATH'],r['DATA_FS'],r['DATA_TYPE'],r['INIT_FS']), ('LINK','RW','ubifs','RO'))
            self.assertTrue(r['APP_KIB'].isdigit())
