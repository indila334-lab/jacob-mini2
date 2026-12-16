"""Offline-only. The real voice programs are decoded and compared, never run."""
import gzip
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr
import zipfile

from natural.fit.build import HERE, build_agent, manifest, original, unpack, sha
from natural.fit.delta import decode
import test_natural_device as model

ZIP = Path(os.environ.get('JACOB_FIT_ZIP', HERE/'termux/Jacob-Switch3.zip'))
QEMU = os.environ.get('JACOB_TEST_QEMU') or shutil.which('qemu-arm')


def load(path=None):
    with zipfile.ZipFile(path or ZIP) as z:
        entries = {name:z.read(name) for name in z.namelist()}
    if entries.pop('SHA256SUMS') != manifest(entries):
        raise ValueError('bad ZIP')
    files, pins, sums = unpack(entries['__main__.py'])
    return entries, files, pins, sums


def expected_agent(entries,files,ready):
    profile=json.loads(files['params.json'])['profile']
    if profile=='mini2-jacob-ready-fit':
        return gzip.decompress(ready['agent.gz'])
    if profile not in ('mini2-jacob-light','mini2-jacob-pause','mini2-jacob-switch'):
        raise ValueError('unknown compact release')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        (root/'wake').mkdir()
        (root/'vad').mkdir()
        for key,data in entries.items():
            path=key.removeprefix('source/natural/')
            if path in ('go.mod','go.sum','wake/jacob.f32','vad/silero.q16') or ('/' not in path and path.endswith('.go')):
                (root/path).write_bytes(data)
        return build_agent(root,root/'agent')


def ssh_requests(path, reference):
    """Capture final quoted exec strings and stdin separately, without running SSH."""
    app=runpy.run_path(str(path))['install'].__globals__
    _,files,pins,sums=load(path)
    files.update({'pcm-output-armhf':b'dummy','SHA256SUMS':sums})
    requests=[]
    def ssh(argv,**kwargs):
        requests.append((argv[-1],kwargs['input']))
        out='OK'
        if len(requests)==1:
            names=('pcm-output-armhf','voice-agent.gz','voice-capture','agent.diff.gz')
            out='NEW\n' + ''.join(f'{k} {reference}\n' for k in names if k in pins)
        return subprocess.CompletedProcess(argv,0,stdout=out.encode())
    with patch.object(subprocess,'run',ssh),redirect_stdout(io.StringIO()):
        app['install'](['ssh'],files)
        app['manage'](['ssh'],'trial','a'*24,b'private_fixture')
        app['progress'](['ssh'],'a'*24)
        app['manage'](['ssh'],'rollback')
        app['connection']=lambda host:['ssh']
        with patch('sys.argv',[str(path),'--status']),patch.object(os,'umask'):
            app['main']()
    return requests


class ReadyStorage(unittest.TestCase):
    def test_numbered_build_keeps_switch2_device_helpers_and_voice_settings(self):
        _,files,pins,_=load()
        params=json.loads(files['params.json'])
        if not params.get('numbered_light_results'):
            self.skipTest('earlier release')
        _,old,prior,_=load(HERE/'termux/Jacob-Switch2.zip')
        self.assertEqual(pins.keys(),prior.keys())
        self.assertEqual({name for name in pins if pins[name]!=prior[name]},
                         {'params.json','agent.sha256','switch.diff.gz'})
        self.assertIs(params.pop('numbered_light_results'),True)
        self.assertEqual(params,json.loads(old['params.json']))

    def test_dropbear_exec_limit_all_paths(self):
        # A reference in versions has a longer path than one in saved.
        requests=ssh_requests(ZIP,1)
        self.assertEqual(len(requests),6)
        self.assertGreater(len(requests[1][1]),9000)
        self.assertEqual(requests[2][1],b'private_fixture')
        for cmd,_ in requests:
            self.assertLessEqual(len(cmd.encode()),9000)
            self.assertNotIn('private_fixture',cmd)

    def test_exact_published_ready_and_voice(self):
        entries, files, pins, sums = load()
        ready, _ = original('Ready')
        voice, _ = original('Voice')
        self.assertEqual(entries['DEVICE.sha256'],sums)
        meta = json.loads(entries['release.json'])
        self.assertEqual(meta['sha256'],pins)
        self.assertEqual(meta['release'],sha(sums))
        self.assertFalse(meta['hardware_verified'])
        self.assertLess(meta['required_kib_with_shared_files'],2504)
        self.assertEqual(files['voice-agent.gz'],voice['agent.gz'])
        self.assertEqual(files['voice-capture'],voice['capture'])
        params=json.loads(files['params.json'])
        self.assertEqual(params['service_activation'],'locked')
        if params['profile'] in ('mini2-jacob-pause','mini2-jacob-switch'):
            self.assertEqual(sha(entries['source/natural/vad/silero.q16']),params['speech_activity']['sha256'])
            self.assertEqual(entries['licenses/silero-vad.txt'],(HERE/'vad/LICENSE').read_bytes())
            self.assertFalse(params['absolute_volume_gate'])
            self.assertFalse(params['speech_activity']['modifies_pcm'])
            self.assertEqual(params['wake_min_logit_exclusive'],3.0)
            self.assertEqual(params['pause_ms'],1200)
            self.assertNotIn('sparse_pause',params)
            self.assertFalse(any(k.endswith(('.s16','.wav','.pcm','.log','.whl')) for k in entries))
        for k,old,new in [('agent',gzip.decompress(voice['agent.gz']),expected_agent(entries,files,ready)),
                          ('capture',voice['capture'],ready['capture'])]:
            result=decode(old,files[k+'.diff.gz'])
            if k=='agent' and 'switch.diff.gz' in files:
                prior=json.loads((HERE/'pause-release.json').read_text())
                self.assertEqual(sha(result),prior['runtime_sha256']['agent'])
                self.assertEqual(sha(files['agent.diff.gz']),prior['sha256']['agent.diff.gz'])
                self.assertEqual(params['derived_from'],prior['release'])
                result=decode(result,files['switch.diff.gz'])
            self.assertEqual(result,new)
            self.assertEqual(files[k+'.sha256'],(sha(new)+'\n').encode())
            self.assertEqual(meta['runtime_sha256'][k],sha(new))

    @unittest.skipUnless(QEMU,'needs qemu-arm')
    def test_arm_stream_and_corrupt_reference(self):
        entries,files,_,_=load()
        ready,_=original('Ready')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name,data in files.items():
                (root/name).write_bytes(data)
            (root/'compose').rename(root/'arm')
            (root/'arm').chmod(0o500)
            (root/'compose').write_text(f'#!/bin/sh\nexec "{QEMU}" -cpu cortex-a7 ./arm\n')
            (root/'compose').chmod(0o500)
            shell=['sh']
            if os.environ.get('JACOB_TEST_BUSYBOX'):
                box=os.environ['JACOB_TEST_BUSYBOX']
                shell=[box,'sh']
                for cmd in ('gzip','sha256sum','cut','chmod'):
                    (root/cmd).symlink_to(box)
            def run(*args):
                return subprocess.run(shell+['expand.sh',*args],cwd=root,capture_output=True,timeout=25,
                                      env={**os.environ,'PATH':str(root)+':'+os.environ['PATH']})
            (root/'work').mkdir()
            self.assertEqual(run('--check').returncode,0)
            self.assertEqual(run('--expand','work').returncode,0)
            self.assertEqual((root/'work/agent').read_bytes(),expected_agent(entries,files,ready))
            self.assertEqual((root/'work/capture').read_bytes(),ready['capture'])
            self.assertNotEqual(run('--expand','work').returncode,0)
            if 'switch.diff.gz' in files:
                for key in ('agent.diff.gz','switch.diff.gz'):
                    (root/key).write_bytes(files[key][:32])
                    self.assertNotEqual(run('--check').returncode,0)
                    (root/key).write_bytes(files[key])
            (root/'voice-agent.gz').write_bytes(files['voice-agent.gz'][:32])
            self.assertNotEqual(run('--check').returncode,0)
            (root/'voice-agent.gz').write_bytes(files['voice-agent.gz'])
            (root/'capture.diff.gz').write_bytes(files['capture.diff.gz'][:-83])
            self.assertNotEqual(run('--check').returncode,0)


def populate(app, base, files):
    app['PINS']={k:sha(v) for k,v in files.items()}
    files['SHA256SUMS']=manifest(files)
    app['RELEASE']=sha(files['SHA256SUMS'])
    app['BASE']=str(base)
    app['V']=str(base/'versions'/app['RELEASE'])
    if 'switch.diff.gz' in files:
        prior=base/'saved'/app['PAUSE_RUN']
        prior.mkdir(parents=True)
        for key in ('voice-agent.gz','voice-capture','agent.diff.gz','pcm-output-armhf'):
            (prior/key).write_bytes(files[key])
            (prior/key).chmod(0o500 if key=='pcm-output-armhf' else 0o400)
        return prior
    prior=base/'saved'/app['VOICE_RUN']
    prior.mkdir(parents=True)
    for dest,name in [('agent.gz','voice-agent.gz'),('capture','voice-capture'),('pcm-output-armhf','pcm-output-armhf')]:
        (prior/dest).write_bytes(files[name])
        (prior/dest).chmod(0o400 if dest.endswith('.gz') else 0o500)
    return prior


def before(prior):
    return {f.name:(f.stat().st_ino,stat.S_IMODE(f.stat().st_mode),sha(f.read_bytes())) for f in prior.iterdir()}


def fake_space(root,kib):
    path=root/'tools/df'
    path.write_text(f'#!/bin/sh\necho "/dev/test 50000 0 {kib} 96% /data"\n')
    path.chmod(0o700)


@unittest.skipUnless(QEMU,'needs qemu-arm')
class FitInstaller(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=root=Path(tmp.name)
        (root/'tools').mkdir()
        (root/'data/opt').mkdir(parents=True)
        self.base=root/'data/opt/jacob-natural'
        (root/'tools/uname').write_text('#!/bin/sh\necho armv7l\n')
        (root/'tools/uname').chmod(0o700)
        (root/'tools/ssh').write_text(f'#!/bin/sh\nexport PATH="{root}/tools:$PATH"\nexec sh -c "$1"\n')
        (root/'tools/ssh').chmod(0o700)
        self.ssh=[str(root/'tools/ssh')]
        fake_space(root,2504)
        if os.environ.get('JACOB_TEST_BUSYBOX'):
            for cmd in ('sh','awk','tar','ln','gzip','sha256sum','cut','chmod','mv','mkdir','rmdir'):
                (root/'tools'/cmd).symlink_to(os.environ['JACOB_TEST_BUSYBOX'])
        ns=runpy.run_path(str(ZIP))
        self.app=ns['install'].__globals__
        self.app['HOME']=root
        entries,files,_,_=load()
        self.files=files
        self.meta=json.loads(entries['release.json'])
        # Substitutes only the private player and the ARM launcher for this
        # storage test. The delivered ARM helper itself runs under Cortex-A7.
        files['pcm-output-armhf']=b'p'*875164
        (root/'arm').write_bytes(files['compose'])
        (root/'arm').chmod(0o500)
        # Match the published tar block count as well as the flash allocation.
        launcher=f'#!/bin/sh\nexec "{QEMU}" -cpu cortex-a7 "{root}/arm"\n#'.encode()
        files['compose']=launcher.ljust(len(files['compose']),b' ')
        self.old=populate(self.app,self.base,files)
        self.v=Path(self.app['V'])
        self.checkpoint=before(self.old)
        self.app['config']=lambda:self.fail('read account during installation')
        self.app['manage']=lambda *args:self.fail('ran voice manager during installation')

    def test_owner_space_2504_reuse_and_local_restore(self):
        a=self.app
        with redirect_stdout(io.StringIO()) as log:
            a['install'](self.ssh,self.files)
        self.assertIn('available_2504_required_'+str(self.meta['required_kib_with_shared_files']),log.getvalue())
        params=json.loads(self.files['params.json'])
        marker={'mini2-jacob-switch':'SWITCH3' if params.get('numbered_light_results') else 'SWITCH',
                'mini2-jacob-light':'LIGHT','mini2-jacob-pause':'PAUSE'}.get(params['profile'],'READY')
        self.assertIn(marker+'_BINARIES_VERIFIED=2',log.getvalue())
        self.assertEqual(self.checkpoint,before(self.old))
        for name in self.meta['shared_files']:
            leaf=name if 'switch.diff.gz' in self.files else name.removeprefix('voice-')
            self.assertTrue((self.v/name).samefile(self.old/leaf))
        self.assertFalse((self.base/'active').exists())
        self.assertFalse((self.base/'enabled').exists())
        self.old.rename(self.old.with_name('offline'))
        with redirect_stdout(io.StringIO()) as log:
            a['install'](self.ssh,self.files)
        self.assertIn('NATURAL_REUSE=',log.getvalue())
        subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=self.v,check=True,capture_output=True)

    def test_preserves_previous_version_and_snapshots(self):
        profile=json.loads(self.files['params.json'])['profile']
        if profile=='mini2-jacob-ready-fit':
            self.skipTest('Light and Pause only')
        previous={'mini2-jacob-switch':'pause','mini2-jacob-pause':'light'}.get(profile,'fit')
        prior=json.loads((HERE/(previous+'-release.json')).read_text())
        old_version=self.base/'versions'/prior['release']
        old_version.mkdir(parents=True)
        (old_version/'sentinel').write_bytes(b'protected')
        unchanged=before(old_version)
        fake_space(self.root,{'pause':500,'light':1600}.get(previous,2504-prior['required_kib_with_shared_files']))
        with redirect_stdout(io.StringIO()):
            self.app['install'](self.ssh,self.files)
        self.assertNotEqual(self.v,old_version)
        self.assertTrue(self.v.is_dir())
        self.assertEqual(before(old_version),unchanged)
        self.assertEqual(before(self.old),self.checkpoint)
        self.assertFalse((self.base/'enabled').exists())
        self.assertFalse((self.base/'active').exists())
        help_for=self.app['light_help']
        self.assertIn('группу',help_for('LAMP_ON_AMBIGUOUS'))
        self.assertIn('подсветку',help_for('BACKLIGHT_OFF_AMBIGUOUS'))
        self.assertIn('не отправлена',help_for('BACKLIGHT_ON_FORMAT'))
        self.assertIn('перед повтором',help_for('BACKLIGHT_ON_ACTION_NETWORK'))
        self.assertIn('после команды',help_for('BACKLIGHT2_ON_CHECK_AUTH'))
        self.assertEqual('',help_for('BACKLIGHT_ON_PRIVATE_TEXT'))

    def test_wrong_base_or_short_flash_never_publishes(self):
        for kib in (self.meta['required_kib_with_shared_files']-1,2504):
            fake_space(self.root,kib)
            if kib==2504:
                leaf='voice-agent.gz' if 'switch.diff.gz' in self.files else 'agent.gz'
                (self.old/leaf).rename(self.old/'other')
                (self.old/leaf).symlink_to('other')
            with redirect_stderr(io.StringIO()) as err, self.assertRaisesRegex(SystemExit,'24'):
                self.app['install'](self.ssh,self.files)
            self.assertIn('JACOB_FLASH_KIB',err.getvalue())
            self.assertEqual(list((self.base/'versions').iterdir()),[])
            self.assertFalse((self.base/'active').exists())

    def test_corruption_after_transfer_prevents_publish(self):
        a=self.app
        stream=a['stream']
        def corrupt(files):
            self.assertNotIn('voice-agent.gz',files)
            return stream({**files,'capture.diff.gz':b'broken'})
        a['stream']=corrupt
        with self.assertRaisesRegex(SystemExit,'22'):
            a['install'](self.ssh,self.files)
        self.assertFalse(self.v.exists())
        self.assertEqual(list((self.base/'versions').iterdir()),[])
        self.assertEqual(self.checkpoint,before(self.old))


class FitTrial(unittest.TestCase):
    def setUp(self):
        import struct
        device=self.device=model.NaturalDevice()
        self.addCleanup(device.doCleanups)
        device.setUp()
        a=self.app=device.app
        self.root=root=device.root
        self.base=device.base
        files=dict(device.files)
        del files['SHA256SUMS']
        cc=root/'compose'
        subprocess.run(['cc','-Os','-Wall','-Werror',HERE/'fit/compose.c','-o',cc],check=True)
        files['compose']=cc.read_bytes()
        files['expand.sh']=(HERE/'fit/expand.sh').read_bytes()
        for name,src,target in [('agent',b'reference-1',gzip.decompress(files.pop('agent.gz'))),
                                ('capture',b'reference-2',files.pop('capture'))]:
            files['voice-agent.gz' if name=='agent' else 'voice-capture']=gzip.compress(src) if name=='agent' else src
            files[name+'.diff.gz']=gzip.compress(struct.pack('<4sIIIII',b'JFI1',len(src),len(target),len(src),len(target),0)+target)
            files[name+'.sha256']=(sha(target)+'\n').encode()
        # Reconstruct the stand-in over two real pipes with the same format as Switch.
        files['switch.diff.gz']=files['agent.diff.gz']
        base=gzip.decompress(files['voice-agent.gz'])
        files['agent.diff.gz']=gzip.compress(struct.pack('<4sIIIII',b'JFI1',len(base),len(base),len(base),len(base),0)+base)
        self.old=populate(a,self.base,files)
        self.checkpoint=before(self.old)
        self.files=files
        fake_space(root,2504)
        a['install'](device.ssh,files)

    def test_trial_without_phone_then_checked_copy_and_rollback(self):
        a,d=self.app,self.device
        a['prepare_phone'](self.files)
        a['manage'](d.ssh,'trial',d.id,b'{"offline":"private_fixture"}')
        d.wait(lambda:(d.stage/'exit').is_file())
        self.assertTrue((self.root/'running').exists())
        self.assertEqual((d.stage/'restore').read_text().strip(),'confirmed')
        for name in ('agent','capture','client.json'):
            self.assertFalse((d.stage/name).exists())
        snap=self.base/'saved'/d.id
        self.assertTrue(snap.is_dir())
        self.assertEqual(before(self.old),self.checkpoint)
        for f in ('voice-agent.gz','voice-capture','pcm-output-armhf','agent.diff.gz','switch.diff.gz','capture.diff.gz','compose'):
            self.assertTrue((snap/f).samefile(Path(a['V'])/f))
        self.old.rename(self.old.with_name('old-offline'))
        d.stage.rename(self.root/'old-ram')
        subprocess.run(['sh','expand.sh','--check'],cwd=snap,check=True)
        with patch.object(os,'link',None),redirect_stdout(io.StringIO()) as output:
            a['monitor'](d.ssh,d.id,self.files)
        folder=self.root/'jacob-working/natural'/('baseline-'+d.id)
        self.assertIn('PHONE_COPY_VERIFIED files='+str(len(list(folder.iterdir()))),output.getvalue())
        for dest,sums in [(snap,'MANIFEST.sha256'),(folder,'PHONE.sha256')]:
            subprocess.run(['sha256sum','-c',sums],cwd=dest,check=True,capture_output=True)
            self.assertNotIn(b'private_fixture',b''.join(p.read_bytes() for p in dest.iterdir()))
        self.assertIn('STOCK_RESTORE=confirmed',a['manage'](d.ssh,'rollback'))
        self.assertFalse((self.base/'enabled').exists())
        self.assertFalse((self.root/'etc/init.d/S99zzjacob').exists())

    def test_no_room_for_snapshot_before_trial(self):
        d=self.device
        fake_space(self.root,16)
        with self.assertRaisesRegex(SystemExit,'24'):
            self.app['manage'](d.ssh,'trial',d.id,b'{}')
        self.assertFalse(d.stage.exists())
        self.assertTrue((self.root/'running').exists())
        self.assertIn('STOCK_RESTORE=confirmed',self.app['manage'](d.ssh,'rollback'))

    def test_abort_during_running_trial(self):
        a,d=self.app,self.device
        # Simulate the long waiting period by pausing the fixture before its
        # outcome. Stop is delivered by the real manager and controller.
        body=self.files['switch.diff.gz']
        raw=gzip.decompress(body)
        long_input=raw.replace(b'sleep 0.6',b'sleep 8.0')
        self.assertNotEqual(raw,long_input)
        updated={k:v for k,v in self.files.items() if k!='SHA256SUMS'}
        updated['switch.diff.gz']=gzip.compress(long_input)
        updated['agent.sha256']=(sha(long_input[24:])+'\n').encode()
        a['PINS']={k:sha(v) for k,v in updated.items()}
        updated['SHA256SUMS']=manifest(updated)
        a['RELEASE']=sha(updated['SHA256SUMS'])
        a['V']=str(self.base/'versions'/a['RELEASE'])
        a['install'](d.ssh,updated)
        a['manage'](d.ssh,'trial',d.id,b'{}')
        d.wait(lambda:(d.stage/'agent.owner').is_file())
        self.assertFalse((self.root/'running').exists())
        self.assertIn('STOCK_RESTORE=confirmed',a['manage'](d.ssh,'rollback'))
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((d.stage/'client.json').exists())
        self.assertFalse((d.stage/'capture').exists())
        self.assertFalse((d.stage/'agent').exists())
        self.assertEqual(self.checkpoint,before(self.old))
        self.assertFalse((self.base/'saved'/d.id).exists())
