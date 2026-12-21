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

    def test_pinned_zip(self):
        src=Path('natural/termux/Jacob-Duo1-RAM.zip')
        self.assertEqual(a.digest(src.read_bytes()), a.ARCHIVE)
        with a.zipfile.ZipFile(src) as z:
            self.assertEqual(a.digest(z.read('__main__.py')),a.SOURCE)


from natural.keep import stage as stage_app


class Stage(Keep):
    def setUp(self):
        super().setUp()
        self.dest=self.root/'jacob-duo1'
        self.free=11476
        self.uid=str(os.getuid())
        for f in ('proc/sys/kernel/random/uuid','proc/meminfo'):
            path=self.root/f
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text('MemAvailable: 105000\n' if 'meminfo' in f else 'd'*32)
        (self.root/'proc/mounts').write_text('dev / ubifs rw,noatime 0 0\ntmpfs '+str(self.root)+'/dev/shm tmpfs rw 0 0\n')
        template=self.translate(stage_app.TEMPLATE)
        context=patch.object(stage_app,'TEMPLATE',template)
        context.start()
        self.addCleanup(context.stop)

    def translate(self,cmd):
        for name in ('dev/shm','proc','sys/class','system','etc','jacob-duo1'):
            cmd=cmd.replace('/'+name,str(self.root)+'/'+name)
        cmd=cmd.replace('*/'+str(self.root).lstrip('/')+'/etc/', '*/etc/')
        cmd=cmd.replace('ls -ldn / |','ls -ldn '+str(self.root)+' |').replace('= 0 ] || exit 72','= '+self.uid+' ] || exit 72')
        return (cmd.replace("------ 0'", "------ "+self.uid+"'")
                .replace('$(id -u)" = 0','$(id -u)" = '+self.uid))

    def execute(self,script,data=b''):
        prefix='set -eu\numask 077\npidof(){ case "$1" in agent) echo 121;; *) return 0;; esac; }\ndf(){ echo "dev 66400 0 '+str(self.free)+' 1% /"; }\n'
        sh=os.environ.get('JACOB_TEST_BUSYBOX')
        shell=[sh,'sh'] if sh else ['sh']
        proc=subprocess.run(shell+['-c',prefix+script],input=data,stdout=subprocess.PIPE)
        a.require(proc.returncode==0,'DEVICE_'+str(proc.returncode))
        return proc.stdout

    def remote(self,cmd,data=b''):
        cmd=self.translate(cmd).replace('sh restore.sh check','(set -- check; . ./restore.sh)')
        return self.execute(cmd,data)

    def stage(self):
        stage_app.stage(a.audit())

    def test_stage_twice(self):
        old={p:p.stat().st_mtime_ns for p in self.root.rglob('*')}
        self.stage()
        for p,m in old.items():
            self.assertEqual(p.stat().st_mtime_ns,m)
        after={p:p.stat().st_mtime_ns for p in self.root.rglob('*')}
        self.stage()
        self.assertEqual(after,{p:p.stat().st_mtime_ns for p in self.root.rglob('*')})
        self.assertEqual(len(list(self.dest.iterdir())),7)
        self.assertFalse((self.dest/'ENABLED').exists())
        self.assertEqual((self.dest/'client.json').read_bytes(),a.config())
        self.assertEqual(a.gzip.decompress((self.dest/'agent.gz').read_bytes()),self.files['agent'])

    def test_low(self):
        self.free=1000
        with self.assertRaisesRegex(SystemExit,'NO_SPACE'):
            self.stage()
        self.assertFalse(self.dest.exists())

    def test_modified(self):
        self.stage()
        bad=self.dest/'agent.gz'
        bad.chmod(0o600)
        bad.write_bytes(b'changed')
        with self.assertRaisesRegex(SystemExit,'DEVICE_85'):
            self.stage()
        self.assertEqual(bad.read_bytes(),b'changed')

    def test_inactive_and_conflict(self):
        self.stage()
        start='cd '+str(self.dest)+'; set -- worker; . ./restore.sh'
        self.execute(start)
        (self.dest/'ENABLED').write_text(self.rel)
        self.execute(start)
        self.assertEqual(len(list((self.root/'dev/shm').glob('jacob-ram.*'))),1)
        self.assertTrue(self.lock.exists())

    def test_future_boot_with_stub(self):
        # A separate simulated boot with fresh tmpfs, no live process, no microphone.
        self.stage()
        (self.dest/'ENABLED').write_text(self.rel)
        boot=self.root/'next'
        (boot/'dev/shm').mkdir(parents=True)
        for k in ('etc','system','sys'):
            (boot/k).symlink_to(self.root/k)
        (boot/'proc/sys/kernel/random').mkdir(parents=True)
        (boot/'proc/sys/kernel/random/uuid').write_text('c'*32)
        (boot/'proc/meminfo').write_text('MemAvailable: 111000\n')
        (boot/'proc/asound').symlink_to(self.root/'proc/asound')
        (boot/'proc/mounts').write_text('dev / ubifs rw,noatime 0 0\ntmpfs '+str(boot)+'/dev/shm tmpfs rw 0 0\n')
        script=(self.dest/'restore.sh').read_text().replace(str(self.root)+'/proc/',str(boot)+'/proc/').replace(
            str(self.root)+'/dev/shm',str(boot)+'/dev/shm')
        # Substitute the outer boot worker's paths, never replace real files.
        cmd='pidof(){ [ "$1" != agent ]; }\nset -- worker\n'+script
        self.free=111000
        block=self.dest/'DISABLED'
        block.touch()
        self.execute(cmd)
        self.assertFalse(list((boot/'dev/shm').iterdir()))
        block.unlink()
        self.assertEqual(self.execute(cmd),b'unused\n')
        v=boot/'dev/shm'/('jacob-ram.'+'c'*24)/'kit'
        for name,body in self.files.items():
            self.assertEqual((v/name).read_bytes(),body)
        self.assertTrue(self.lock.exists())

    def test_missing_tool(self):
        with patch.object(a,'remote',return_value=b'tar\n'), self.assertRaisesRegex(SystemExit,'MISSING_tar'):
            stage_app.stage((self.run_id,'ROOT=RW UBIFS\nHOOK=ABSENT\nDEST=NEW\nFREE_KIB=11476',self.files,a.config()))
        self.assertFalse(self.dest.exists())

    def test_future_failure_paths(self):
        self.stage()
        (self.dest/'ENABLED').write_text(self.rel)
        # Model a fresh system without capture ownership. Replace sleeps only
        # inside the test and verify bounded waiting, not a spin on the device.
        worker=(self.dest/'restore.sh').read_text().replace(str(self.lock),str(self.root/'fixture-lock'))
        cmd='set -- worker\nsleep(){ :; }\npidof(){ return 1; }\n'+worker
        with self.assertRaisesRegex(SystemExit,'DEVICE_62'):
            self.execute(cmd)
        cmd='set -- worker\npidof(){ [ "$1" != agent ]; }\n'+worker
        self.free=1000
        with self.assertRaisesRegex(SystemExit,'DEVICE_63'):
            self.execute(cmd)
        self.free=110000
        (self.root/'system/vendor/quasar/version_full').write_text('test-only')
        with self.assertRaisesRegex(SystemExit,'DEVICE_52'):
            self.execute(cmd)
        self.assertEqual(len(list((self.root/'dev/shm').glob('jacob-ram.*'))),1)


class Adapter(unittest.TestCase):
    def test_adapter_and_disable(self):
        folder=Path('natural/keep')
        body=stage_app.runner()
        expected=a.digest(body)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'duo'
            root.mkdir(mode=0o700)
            stub=b'#!/bin/sh\n[ "$1" = start ] || exit 7\necho attempted > trace\nexit 9\n'
            (root/'restore.sh').write_bytes(stub)
            def run(tool,translate=True):
                src=(folder/tool).read_text()
                self.assertIn(expected,src)
                src=src.replace('/jacob-duo1',str(root)).replace("------ 0'", "------ "+str(os.getuid())+"'")
                if translate:
                    src=src.replace(expected,a.digest(stub))
                return subprocess.check_output(['sh','-c',src,'sh','start'])
            run('dispatch.sh')
            self.assertFalse((root/'trace').exists())
            (root/'ENABLED').touch()
            run('dispatch.sh',False)
            self.assertFalse((root/'trace').exists())
            run('dispatch.sh')
            self.assertTrue((root/'trace').exists())
            stamp=(root/'trace').stat().st_mtime_ns
            for _ in range(2):
                self.assertEqual(run('disable.sh'),b'NEXT_START_DISABLED\n')
                run('dispatch.sh')
                self.assertEqual((root/'trace').stat().st_mtime_ns,stamp)
            self.assertTrue((root/'ENABLED').exists())
            self.assertTrue((root/'DISABLED').exists())
