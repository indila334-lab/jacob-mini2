import json
from pathlib import Path
import runpy
import os
import subprocess
import tempfile
import unittest
import zipfile
from natural.ram import build

class DirectRAM(unittest.TestCase):
    def test_bound_variants(self):
        path=build.NATURAL/'termux/Jacob-Switch5-RAM.zip'
        info=json.loads((build.NATURAL/'switch5-ram-release.json').read_text())
        self.assertEqual(build.sha(path.read_bytes()),info['termux_zip_sha256'])
        with zipfile.ZipFile(path) as z:
            files,pins,inv=build.unpack(z.read('__main__.py'))
            self.assertEqual(info['sha256'],pins)
            self.assertEqual(inv,z.read('DEVICE.sha256'))
        a=runpy.run_path(str(path))['main'].__globals__
        new,_=a['name_updates']({}, {'свет на кухне':'extra2'}, {})
        self.assertEqual(new['свет на кухню'],'extra2')
        new,_=a['name_updates']({}, {'кухня':'extra1','кухню':'extra2'}, {})
        self.assertNotIn('свет на кухню',new)
        self.assertFalse(info['hardware_verified'])
        self.assertEqual(info['flash_kib'],0)

    def test_audio_owners_only(self):
        a=runpy.run_path(str(build.NATURAL/'termux/Jacob-Audio-Roles.py'))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for k,v in [('q','private matter'),('proc/asound/card0/pcm0c/sub0/status','owner_pid   : 34'),
                        ('proc/34/comm','maind'),('proc/asound/card0/pcm0p/sub0/status','closed'),
                        ('proc/asound/card1/pcm2c/sub0/status','owner_pid : 35'),('proc/35/comm','private\n'),('proc/36/comm','matterd\n')]:
                p=root/k
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(v+'\n')
            script=a['PROBE'].replace('/proc/',d+'/proc/').replace('/system/vendor/quasar',d).replace('/dev/shm',d)
            shell=[os.environ['JACOB_TEST_BUSYBOX'],'sh'] if os.getenv('JACOB_TEST_BUSYBOX') else ['sh']
            def state():
                return {p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
            before=state()
            raw=subprocess.check_output(shell+['-c','pidof() { return 0; }\n'+script])
            report=a['clean'](raw)
            self.assertEqual(state(),before)
            for expect in ('pcm_c=maind','pcm_c=other','pcm_p=closed','q_matter=mentioned','task_matter=mentioned'):
                self.assertIn(expect,report)
            self.assertNotIn('private',report)
            with self.assertRaises(ValueError):a['clean'](raw+b'pcm_c=private\n')
