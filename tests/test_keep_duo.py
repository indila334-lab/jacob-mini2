"""Private host model. No real device, network, init or audio."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from natural.keep import audit as a


class Keep(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=self.root=Path(temp.name)
        self.run_id='1'*24
        self.rel='a'*64
        self.b=root/('dev/shm/jacob-ram.'+self.run_id)
        self.v=self.b/'kit'
        self.d=self.b/'work'
        self.lock=root/'dev/shm/jacob-independent-capture.lock'
        self.phone=root/'phone'
        self.kit=self.phone/'kit'
        for f in (self.v,self.d,self.lock,self.kit,root/'proc/121',root/'proc/120',root/'etc/init.d'):
            f.mkdir(parents=True,mode=0o700)
        for f in ('system/vendor/quasar/version_full','system/vendor/quasar/quasar.cfg',
                  'etc/ssl/certs/ca-certificates.crt','sys/class/gpio/gpio414/value',
                  'proc/asound/card0/pcm0p/sub0/status'):
            p=root/f
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(a.FW if 'version_full' in f else '1')
        (root/'etc/init.d/rcS').write_text('for i in /etc/init.d/S??*; do\n')
        (root/'proc/mounts').write_text('dev / ubifs rw,noatime 0 0\n')
        (self.lock/'owner').write_text(self.run_id)
        (self.d/'pulse').touch()
        (self.d/'pcm-output-armhf').symlink_to(self.v/'pcm-output-armhf')
        self.files={'agent':b'host fake','house.sh':b'echo unused','pcm-output-armhf':b'fake player'}
        self.files['SHA256SUMS']=a.manifest(self.files)
        self.rel=a.digest(self.files['SHA256SUMS'])
        (self.b/'release').write_text(self.rel)
        for name,data in self.files.items():
            (self.v/name).write_bytes(data)
        (root/'proc/121/exe').symlink_to(self.v/'agent')
        (root/'proc/121/status').write_text('PPid: 120\n')
        (root/'proc/120/cwd').symlink_to(self.v)
        for pid,args in [('121',[self.v/'agent','duo',self.d,self.run_id,self.rel]),
                         ('120',['sh',self.v/'house.sh','run',self.rel,self.run_id])]:
            (root/'proc'/pid/'cmdline').write_bytes(('\0'.join(map(str,args))+'\0').encode())
        archive=Path('natural/termux/Jacob-Duo1-RAM.zip')
        shutil.copyfile(archive,self.phone/ archive.name)
        source=a.zipfile.ZipFile(archive).read('__main__.py')
        copies=dict(self.files,**{'install.py':source})
        copies['PHONE.sha256']=a.manifest(copies)
        for name,data in copies.items():
            (self.kit/name).write_bytes(data)
            (self.kit/name).chmod(0o400)
        for file in ('xiaozhi_test.json','xiaozhi_response.json'):
            (self.phone/file).write_text(json.dumps(dict(uuid='test',mac='test',websocket={'url':'wss://example.invalid','token':'test'})))
        ref=self.phone/'ref'
        ref.write_text(json.dumps(dict(release=self.rel,run=self.run_id)))
        pins={n:(len(b),a.digest(b)) for n,b in self.files.items()}
        ctx=patch.multiple(a,HOME=self.phone,REF=ref,KIT=self.kit,RELEASE=self.rel,
                           PHONE=a.digest(copies['PHONE.sha256']),PINS=pins,remote=self.remote)
        ctx.start()
        self.addCleanup(ctx.stop)

    def remote(self,cmd,data=b''):
        for name in ('dev/shm','proc','sys/class','system','etc','jacob-duo1'):
            cmd=cmd.replace('/'+name,str(self.root)+'/'+name)
        cmd=cmd.replace('*/'+str(self.root).lstrip('/')+'/etc/', '*/etc/')
        prefix='set -eu\numask 077\npidof(){ echo 121; }\ndf(){ echo "dev 66400 0 11476 1% /"; }\n'
        sh=os.environ.get('JACOB_TEST_BUSYBOX')
        proc=subprocess.run(([sh,'sh'] if sh else ['sh'])+['-c',prefix+cmd],input=data,stdout=subprocess.PIPE)
        a.require(proc.returncode==0,'DEVICE_'+str(proc.returncode))
        return proc.stdout

    def test_audit(self):
        old={p:p.stat().st_mtime_ns for p in self.root.rglob('*')}
        self.assertIn('ROOT=RW UBIFS',a.audit()[1])
        self.assertEqual(old,{p:p.stat().st_mtime_ns for p in self.root.rglob('*')})

    def test_missing(self):
        (self.kit/'agent').unlink()
        a.audit()
        self.assertEqual((self.kit/'agent').read_bytes(),self.files['agent'])

    def test_wrong_owner(self):
        (self.lock/'owner').write_text('0'*24)
        with self.assertRaisesRegex(SystemExit,'DEVICE_33'):
            a.audit()

    def test_wrong_mode(self):
        (self.root/'proc/121/cmdline').write_bytes(b'wrong')
        with self.assertRaisesRegex(SystemExit,'DEVICE_38'):
            a.audit()
