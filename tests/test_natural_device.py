"""Offline-only integration: real manager, guardian, controller, SSH command stream and archive."""
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from natural.bundle import package, HERE

AGENT = b'''#!/bin/sh
set -eu
d=$2
echo '1 ARMED' > "$d/prompt"
echo ARMED > "$d/state"
echo 1 > "$d/pulse"
if [ "$1" = serve ]; then
 trap 'exit 0' TERM
 while :; do sleep 0.3; done
fi
sleep 0.6
printf '{"run":"%s","release":"%s","turns":18,"end":"IDLE","finished_utc":"2026-01-01T00:00:00Z","trigger":"NAME","cue":"CUE_NOTES","first_frame":"FIRST_FRAME_MS=33","probe":"PROBE_MATCH","light_changes":"101001","extra_changes":2,"volume":false,"context_limits":0,"new_sessions":1,"other_ends":1,"after_limit":0,"check":""}\\n' "$3" "$4" > "$d/outcome.json"
'''

class NaturalDevice(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=root=Path(tmp.name)
        for name in ['stock','shm','data/opt','tools','etc/init.d']:
            (root/name).mkdir(parents=True)
        def tool(name, text):
            path=root/name
            path.write_text('#!/bin/sh\n'+text+'\n')
            path.chmod(0o700)
        tool('tools/uname','echo armv7l')
        tool('tools/pidof',f'test -e {root}/running')
        tool('tools/ssh',f'export PATH={root}/tools:$PATH\nexec sh -c "$1"')
        tool('stock/q',f'''case "$1" in
 stop) rm {root}/running ;;
 start) touch {root}/running ;;
esac''')
        busybox=os.environ.get('JACOB_TEST_BUSYBOX')
        if busybox:
            for cmd in ('sh','awk','grep','tar','sha256sum','gzip','setsid'):
                (root/'tools'/cmd).symlink_to(busybox)
        self.ssh=[str(root/'tools/ssh')]
        self.script=root/'installer.py'
        text=package(AGENT,b'offline-capture',fixture=True)
        text=text.replace('/data/opt',str(root/'data/opt')).replace('/dev/shm',str(root/'shm'))
        self.script.write_text(text)
        a=self.app={'__name__':'fixture','__file__':str(self.script)}
        exec(compile(text,str(self.script),'exec'),a)
        a['HOME']=root
        for path,value in {'gpio':'1','alsa':'closed','running':'yes','stock/quasar.cfg':'stock',
               'stock/.leon-voice-stock.cfg':'stock','stock/.leon-voice-stock.sha256':a['digest'](b'stock'),
               'etc/init.d/rcS':f'for i in {root}/etc/init.d/S??*; do "$i" start; done'}.items():
            (root/path).write_text(value)
        files={p.name:p.read_bytes() for p in (HERE/'device').iterdir() if p.suffix in ('.sh','.json')}
        # Exercise the historical service-only paths in a separate simulated
        # service build. Never enable them in the candidate or its installer.
        if self._testMethodName in ('test_trial_and_boot_rollback','test_no_init_contract_stays_reversible','test_incomplete_trial_cannot_enable'):
            files['params.json']=files['params.json'].replace(b'"service_activation": "locked"',b'"service_activation": "permitted"')
        for name in files:
            if not name.endswith('.sh'):continue
            for src,dst in [('/data/opt','data/opt'),('/dev/shm','shm'),('/etc/init.d','etc/init.d'),
                            ('/system/vendor/quasar','stock'),('/sys/class/gpio/gpio414/value','gpio'),
                            ('/proc/asound/card0/pcm0p/sub0/status','alsa')]:
                files[name]=files[name].replace(src.encode(),str(root/dst).encode())
        files.update({'agent.gz':gzip.compress(AGENT),'agent.sha256':a['digest'](AGENT).encode(),
                      'capture':b'offline-capture','pcm-output-armhf':b'offline-player'})
        a['PINS']={k:a['digest'](v) for k,v in files.items()}
        files['SHA256SUMS']=a['manifest'](files)
        a['RELEASE']=a['digest'](files['SHA256SUMS'])
        a['V']=a['BASE']+'/versions/'+a['RELEASE']
        self.files=files
        self.id='e'*24
        self.stage=root/'shm'/('jacob-natural.'+self.id)
        self.base=Path(a['BASE'])
        self.app['install'](self.ssh,self.files)
        self.addCleanup(self.cleanup)

    def cleanup(self):
        if (self.base/'active').is_file():
            try:self.app['manage'](self.ssh,'rollback')
            except SystemExit:pass
        for path in self.root.rglob('*'):
            if path.is_dir() and not path.is_symlink():path.chmod(0o700)

    def wait(self,condition,seconds=16):
        deadline=time.monotonic()+seconds
        while not condition():
            if time.monotonic()>deadline:
                self.fail('timeout '+str([(str(p.relative_to(self.root)),p.read_text()) for p in self.root.rglob('control.log')]))
            time.sleep(.1)

    def trial(self):
        a=self.app
        a['manage'](self.ssh,'trial',self.id,b'{"offline":"private_fixture"}')
        self.wait(lambda:(self.stage/'exit').is_file())
        status=a['progress'](self.ssh,self.id)
        self.assertTrue(status.startswith('SAVED'),status+' '+(self.stage/'control.log').read_text())
        a['save_phone'](self.files,self.id,status.splitlines())
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.stage/'client.json').exists())
        snap=self.base/'saved'/self.id
        subprocess.run(['sha256sum','-c','MANIFEST.sha256'],cwd=snap,check=True,capture_output=True)
        self.assertTrue((snap/'agent.gz').samefile(Path(a['V'])/'agent.gz'))
        self.assertFalse((snap/'client.json').exists())
        self.assertFalse((self.root/'shm/jacob-independent-capture.lock').exists())

    def test_candidate_has_no_service_even_after_voice(self):
        self.trial()
        self.assertEqual(json.loads(self.files['params.json'])['service_activation'],'locked')
        for name in ('start','enable'):
            with self.assertRaises(SystemExit):
                self.app['manage'](self.ssh,name,self.id,b'{}')
        self.assertFalse((self.root/'etc/init.d/S99zzjacob').exists())
        self.assertFalse((self.base/'client.json').exists())
        self.assertTrue((self.root/'running').exists())

    def test_trial_and_boot_rollback(self):
        self.trial()
        a=self.app
        self.assertIn('BOOT_HOOK_INSTALLED',a['manage'](self.ssh,'enable',self.id,b'{"offline":"private_fixture"}'))
        hook=self.root/'etc/init.d/S99zzjacob'
        self.wait(lambda:(self.base/'active').read_text().strip()!=self.id)
        stage=self.root/'shm'/('jacob-natural.'+(self.base/'active').read_text().strip())
        self.wait(lambda:(stage/'prompt').is_file())
        self.assertFalse((self.root/'running').exists())
        # A normal init stop must not turn a single reboot into an uninstall.
        env={**os.environ,'PATH':str(self.root/'tools')+os.pathsep+os.environ['PATH']}
        subprocess.run(['sh',str(hook),'stop'],env=env,check=True,timeout=22)
        self.assertTrue((self.base/'enabled').is_file())
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.root/'shm/jacob-natural.supervisor').exists())
        (self.root/'shm').rename(self.root/'previous-boot')
        (self.root/'shm').mkdir()
        subprocess.run(['sh',str(self.root/'etc/init.d/rcS')],env=env,check=True,timeout=8)
        self.wait(lambda:next((self.root/'shm').glob('jacob-natural.*/prompt'),None))
        self.assertFalse((self.root/'running').exists())
        self.assertNotEqual(stage.name,'jacob-natural.'+(self.base/'active').read_text().strip())
        self.assertIn('STOCK_RESTORE=confirmed',a['manage'](self.ssh,'rollback'))
        self.assertFalse(hook.exists())
        self.assertFalse((self.base/'client.json').exists())
        self.assertTrue((self.root/'running').exists())
        self.assertTrue((self.base/'saved'/self.id/'MANIFEST.sha256').exists())

    def test_no_boot_without_receipt(self):
        with self.assertRaises(SystemExit):
            self.app['manage'](self.ssh,'enable',self.id,b'{}')
        self.assertFalse((self.root/'etc/init.d/S99zzjacob').exists())
        self.assertTrue((self.root/'running').exists())

    def test_incomplete_trial_cannot_enable(self):
        self.trial()
        manifest=self.base/'saved'/self.id/'MANIFEST.sha256'
        manifest.chmod(0o600)
        manifest.write_bytes(b'')
        with self.assertRaises(SystemExit):
            self.app['manage'](self.ssh,'enable',self.id,b'{}')
        self.assertFalse((self.base/'enabled').exists())
        self.assertTrue((self.root/'running').exists())

    def test_launch_failure_precedes_capture(self):
        path=self.root/'tools/nohup'
        path.write_text('#!/bin/sh\nexit 1\n')
        path.chmod(0o700)
        with self.assertRaises(SystemExit):
            self.app['manage'](self.ssh,'trial',self.id,b'{}')
        self.assertFalse((self.stage/'client.json').exists())
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.stage/'stopping').exists())

    def test_muted_before_stop(self):
        (self.root/'gpio').write_text('0')
        self.app['manage'](self.ssh,'trial',self.id,b'{}')
        self.wait(lambda:(self.stage/'exit').is_file())
        self.assertIn('muted',(self.stage/'control.log').read_text())
        self.assertFalse((self.stage/'stopping').exists())
        self.assertFalse((self.base/'saved'/self.id).exists())
        self.assertFalse((self.stage/'client.json').exists())

    def test_controller_death_restores_without_promotion(self):
        import signal
        self.app['manage'](self.ssh,'trial',self.id,b'{}')
        self.wait(lambda:(self.stage/'agent.owner').is_file())
        # Only the PID of this ephemeral, isolated test's shell.
        pid=int((self.stage/'owner').read_text().split()[0])
        self.assertIn(str(self.root).encode(),Path(f'/proc/{pid}/cmdline').read_bytes())
        os.kill(pid,signal.SIGKILL)
        self.wait(lambda:(self.stage/'guardian-result').exists())
        self.assertEqual((self.stage/'guardian-result').read_text().strip(),'confirmed')
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.stage/'client.json').exists())
        self.assertFalse((self.base/'saved'/self.id).exists())

    def test_no_init_contract_stays_reversible(self):
        self.trial()
        a=self.app
        (self.root/'etc/init.d/rcS').write_text('# no auto start')
        result=a['manage'](self.ssh,'enable',self.id,b'{}')
        self.assertEqual(result,'BOOT_UNAVAILABLE')
        self.assertFalse((self.base/'client.json').exists())
        result=a['manage'](self.ssh,'start',self.id,b'{}')
        run=result.split('=')[1]
        stage=self.root/'shm'/('jacob-natural.'+run)
        self.wait(lambda:(stage/'prompt').exists())
        self.assertFalse((self.root/'running').exists())
        self.assertIn('STOCK_RESTORE=confirmed',a['manage'](self.ssh,'rollback'))

    def test_damaged_guardian_refused_before_stock(self):
        path=Path(self.app['V'])/'guardian.sh'
        path.chmod(0o700)
        path.write_text('broken')
        with self.assertRaises(SystemExit):
            self.app['manage'](self.ssh,'trial',self.id,b'{}')
        self.assertTrue((self.root/'running').exists())
        self.assertFalse(self.stage.exists())

    def test_disconnect_resume_and_independent_kit(self):
        import runpy
        a=self.app
        a['manage'](self.ssh,'trial',self.id,b'{}')
        self.wait(lambda:(self.stage/'exit').is_file())
        # No client was polling. A reboot would remove this volatile directory.
        self.stage.rename(self.root/'old-ram')
        a['monitor'](self.ssh,self.id,self.files)
        boot=self.root/'jacob-working/natural'/('baseline-'+self.id)/'install.py'
        backup=runpy.run_path(str(boot))
        backup['baseline'].__globals__['RELEASE']=a['RELEASE']
        self.assertEqual(backup['baseline'](),b'offline-player')
        self.assertEqual(boot.stat().st_mode & 0o777, 0o400)
        (boot.parent/'capture').chmod(0o600)
        (boot.parent/'capture').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            a['monitor'](self.ssh,self.id,self.files)

    def test_install_then_trial_cli(self):
        from unittest.mock import patch
        a=self.app
        import runpy
        import zipfile
        archive=self.root/'Jacob-Natural.zip'
        with zipfile.ZipFile(archive,'w') as bundle:
            bundle.write(self.script,'__main__.py')
        inner=runpy.run_path(str(archive))
        self.assertEqual(inner['installer_source'](),self.script.read_bytes())
        a['__file__']=inner['__file__']
        a['baseline']=lambda:b'offline-player'
        a['kit']=lambda unused:self.files
        a['config']=lambda:self.fail("install attempted to read private configuration")
        a['connection']=lambda host:self.ssh
        mask=os.umask(0o077)
        try:
            with patch('sys.argv',[str(self.script),'--install']):
                a['main']()
            self.assertTrue((self.root/'running').exists())
            self.assertFalse((self.base/'active').exists())
            self.assertFalse((self.base/'enabled').exists())
            a['config']=lambda:b'{"offline":"private_fixture"}'
            a['install']=lambda *args:self.fail("trial tried to reinstall")
            with patch('sys.argv',[str(self.script),'--trial']):
                a['main']()
        finally:os.umask(mask)
        self.assertFalse((self.base/'enabled').exists())
        self.assertFalse((self.root/'etc/init.d/S99zzjacob').exists())
        self.assertTrue((self.root/'running').exists())
        self.assertTrue(list((self.base/'saved').glob('*/MANIFEST.sha256')))
        self.assertFalse((self.base/'client.json').exists())
        for path in (self.base/'saved').rglob('*'):
            if path.is_file():self.assertNotIn(b'private_fixture',path.read_bytes())

    def test_compact_install_without_changing_parent(self):
        a=self.app
        parent=self.base/'saved'/a['SIX']['run']
        parent.mkdir()
        player=parent/'pcm-output-armhf'
        player.write_bytes(self.files['pcm-output-armhf'])
        player.chmod(0o500)
        v=Path(a['V'])
        v.rename(v.parent/'initial')
        before=player.stat().st_mode
        a['install'](self.ssh,self.files)
        self.assertTrue((v/'pcm-output-armhf').samefile(player))
        self.assertEqual(player.stat().st_mode,before)
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.base/'enabled').exists())
        self.assertFalse((self.base/'active').exists())

    def test_verified_six_rejects_replaced_result(self):
        a=self.app
        saved=self.root/'six'
        saved.mkdir()
        snapshot=dict(self.files)
        record={'run':self.id,'release':a['RELEASE'],'turns':6,'end':'FINISH_COMMAND'}
        snapshot.update({'outcome.json':json.dumps(record).encode(),
                         'verification':b'mode=trial go=0 stock=confirmed\n'})
        snapshot['MANIFEST.sha256']=a['manifest'](snapshot)
        snapshot['install.py']=b'fixture-owner-installer'
        snapshot['PHONE.sha256']=a['manifest'](snapshot)
        a['SIX']={**record,'snapshot_manifest_sha256':a['digest'](snapshot['MANIFEST.sha256']),
                  'installer_sha256':a['digest'](snapshot['install.py'])}
        for name,value in snapshot.items():
            (saved/name).write_bytes(value)
        self.assertEqual(a['verified_six'](saved),b'offline-player')
        snapshot['outcome.json']=b'{}'
        snapshot.pop('PHONE.sha256')
        (saved/'outcome.json').write_bytes(b'{}')
        (saved/'PHONE.sha256').write_bytes(a['manifest'](snapshot))
        with self.assertRaises(ValueError):
            a['verified_six'](saved)

    def test_prearm_status_no_prompt(self):
        from unittest.mock import patch
        a=self.app
        lines=iter(['ACTIVE\nTURN_1','ACTIVE\n1 ARMED\nBUTTON_AVAILABLE\nARMED',
                    'ACTIVE\n1 ARMED\nBUTTON_AVAILABLE\nBOUNDARY_TG006_BLOCKED peak=0.35 required_gt=3.00\nARMED',
                    'ENDED\nrestore=confirmed'])
        a['progress']=lambda *args: next(lines)
        with patch('time.sleep',lambda *_:None):
            with self.assertRaisesRegex(SystemExit,'confirmed'):
                a['monitor'](self.ssh,self.id,self.files)

    def test_voice_recovery_without_android_link_or_new_trial(self):
        import runpy
        from unittest.mock import patch
        a=self.app
        recover=runpy.run_path(str(HERE/'termux/Jacob-Recover-Voice.py'))['recover']
        original=a['prepare_phone'](self.files)
        a['manage'](self.ssh,'trial',self.id,b'{}')
        self.wait(lambda:(self.stage/'exit').is_file())
        self.stage.rename(self.root/'past-ram')
        snapshot=self.base/'saved'/self.id
        receipt=(snapshot/'MANIFEST.sha256').read_bytes()
        def checked_kit(player):
            self.assertEqual(player,b'offline-player')
            return self.files
        a['kit']=checked_kit
        self.addCleanup(a.__setitem__,'manage',a['manage'])
        a['manage']=a['install']=a['config']=lambda *_: self.fail('unexpected live action')
        dest=self.root/'jacob-working/natural'/('baseline-'+self.id)
        with patch('os.link',side_effect=AssertionError('unexpected hard link')):
            recover(a,self.ssh)
            self.assertFalse((original/'install.py').samefile(dest/'install.py'))
            self.assertEqual((dest/'MANIFEST.sha256').read_bytes(),receipt)
            recover(a,self.ssh)
            self.assertEqual(a['saved_player'](dest),b'offline-player')
            path=snapshot/'outcome.json'
            path.chmod(0o600)
            path.write_bytes(b'{}')
            with self.assertRaises(SystemExit):
                recover(a,self.ssh)
            self.assertEqual((dest/'MANIFEST.sha256').read_bytes(),receipt)
