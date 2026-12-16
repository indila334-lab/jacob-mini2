"""Run the RAM launch path in a private host model. No real device, account or audio."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import signal
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from natural.ram import build

ZIP=Path(os.environ.get('JACOB_RAM_ZIP',build.NATURAL/'termux'/build.OUTPUT))
AGENT=b'''#!/bin/sh
set -eu
d=$2
echo '1 ARMED' > "$d/prompt"
echo ARMED > "$d/state"
echo 1 > "$d/pulse"
echo 'VOICE 2 SWITCH_RESULT=GROUP3_ON,GROUP,2,2,2,2,0,OK' > "$d/voice"
echo 'ACTION 3 GROUP3_ON_VERIFIED' > "$d/actions"
sleep 0.6
printf '{"run":"%s","release":"%s","turns":2,"end":"FINISH_COMMAND","finished_utc":"2026-01-01T00:00:00Z","trigger":"NAME","cue":"CUE_NOTES","first_frame":"FIRST_FRAME_MS=33","probe":"PROBE_OTHER","light_changes":"000000","extra_changes":1,"volume":false,"context_limits":0,"new_sessions":1,"other_ends":1,"after_limit":0,"check":""}\\n' "$3" "$4" > "$d/outcome.json"
'''


def load():
    return runpy.run_path(str(ZIP))['main'].__globals__


class Model(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=self.root=Path(temp.name)
        for name in ('stock','shm','data/opt/jacob-natural','tools','phone'):
            (root/name).mkdir(parents=True)
        a=self.a=load()
        a['HOME']=root/'phone'
        a['SHM']=str(root/'shm')
        self.run_id='1'*24
        self.base=root/'shm'/('jacob-ram.'+self.run_id)
        self.d=self.base/'work'
        self.ssh=[str(root/'tools/ssh')]
        def tool(name,text):
            path=root/name
            path.write_text('#!/bin/sh\n'+text+'\n')
            path.chmod(0o700)
        tool('tools/uname','echo armv7l')
        tool('tools/pidof',f'test -e {root}/running')
        tool('tools/ssh',f'export PATH={root}/tools:$PATH\nexec sh -c "$1"')
        tool('tools/df',f'test "$2" = {root}/shm || exit 1\necho "shm 120000 0 $(cat {root}/free) 0% {root}/shm"')
        tool('stock/q',f'''case "$1" in
 stop) echo stop >>{root}/calls; rm {root}/running ;;
 start) echo start >>{root}/calls; touch {root}/running ;;
esac''')
        busybox=os.environ.get('JACOB_TEST_BUSYBOX')
        if busybox:
            for cmd in ('sh','awk','grep','tar','sha256sum','gzip','setsid'):
                (root/'tools'/cmd).symlink_to(busybox)
        for name,value in {'gpio':'1','alsa':'closed','running':'yes','stock/quasar.cfg':'stock',
            'stock/.leon-voice-stock.cfg':'stock','stock/.leon-voice-stock.sha256':a['digest'](b'stock'),
            'mounts':f'tmpfs {root}/shm tmpfs rw,nosuid 0 0\n','free':'120000','data/opt/preserved':'unchanged'}.items():
            (root/name).write_text(value)
        self.flash=self.snapshot()
        mapped={'/dev/shm':'shm','/data/opt':'data/opt','/system/vendor/quasar':'stock',
                '/sys/class/gpio/gpio414/value':'gpio','/proc/asound/card0/pcm0p/sub0/status':'alsa',
                '/proc/mounts':'mounts'}
        def translate(b):
            for src,dst in mapped.items():
                b=b.replace(src.encode(),str(root/dst).encode())
            return b
        a['baseline']=lambda:b'fake player'
        a['PINS']['pcm-output-armhf']=a['digest'](b'fake player')
        # Substitute only hardware and the fake player in an isolated test kit.
        a['RELEASE']=a['digest'](''.join(f'{v}  {n}\n' for n,v in sorted(a['PINS'].items())).encode())
        self.files=a['files_for_trial']()
        for leaf in a['PINS']:
            if leaf.endswith('.sh'):
                self.files[leaf]=translate(self.files[leaf])
        self.files['capture']=b'fake capture'
        self.files['agent']=AGENT
        self.repin()
        remote=a['remote']
        self.lengths=[]
        def local(ssh,script,data=b''):
            self.lengths.append((len(shlex.quote(script)),len(data)))
            return remote(ssh,translate(script.encode()).decode(),data)
        a['remote']=local
        self.addCleanup(self.cleanup)

    def repin(self):
        del self.files['SHA256SUMS']
        self.a['PINS']={n:build.sha(v) for n,v in self.files.items()}
        self.files['SHA256SUMS']=build.manifest(self.files)
        self.a['RELEASE']=build.sha(self.files['SHA256SUMS'])

    def snapshot(self):
        return [(p.name,p.stat().st_mode,p.stat().st_mtime_ns,p.read_bytes() if p.is_file() else b'')
                for p in sorted((self.root/'data').rglob('*'))]

    def cleanup(self):
        if self.d.exists() and not (self.d/'exit').exists() and (self.d/'started').exists():
            (self.d/'stop').touch()
            self.wait(lambda:(self.d/'exit').exists() or (self.d/'guardian-result').exists())
        self.assertEqual(self.snapshot(),self.flash)
        self.assertTrue((self.root/'running').exists())
        self.assertFalse((self.root/'shm/jacob-independent-capture.lock').exists())

    def wait(self,pred):
        deadline=time.monotonic()+26
        while not pred():
            if time.monotonic()>deadline:
                self.fail('model timeout')
            time.sleep(.04)

    def stage(self):
        self.a['stage'](self.ssh,self.run_id,self.files)

    def start(self):
        self.stage()
        self.a['manage'](self.ssh,self.run_id,'trial',b'{"token":"private-secret"}')

    def test_trial(self):
        a=self.a
        a['prepare'](self.files)
        self.start()
        self.wait(lambda:(self.d/'exit').exists())
        out=io.StringIO()
        with redirect_stdout(out):
            a['watch'](self.ssh,self.run_id,self.files,a['Display']())
        print(out.getvalue())
        self.assertIn('RAM_TRIAL_SAVED',out.getvalue())
        self.assertIn('GROUP3_ON_VERIFIED · подтверждений 2/2',out.getvalue())
        self.assertEqual((self.root/'calls').read_text(),'stop\nstart\n')
        self.assertFalse((self.d/'client.json').exists())
        self.assertFalse((self.base/'kit/agent').exists())
        folder=a['root']()/('baseline-'+self.run_id)
        data={p.name:p.read_bytes() for p in folder.iterdir()}
        self.assertEqual(data.pop('PHONE.sha256'),build.manifest(data))
        self.assertFalse(any(b'private-secret' in v for v in data.values()))
        self.assertTrue(all(length<9000 for length,_ in self.lengths))

    def test_ram_short_or_not_tmpfs(self):
        (self.root/'free').write_text('32')
        with self.assertRaisesRegex(SystemExit,'24'):
            self.stage()
        (self.root/'mounts').write_text('none / tmpfs rw 0 0')
        with self.assertRaisesRegex(SystemExit,'26'):
            self.stage()
        self.assertFalse(self.base.exists())
        self.assertFalse((self.root/'calls').exists())

    def test_abort_while_listening(self):
        self.files['agent']=AGENT.replace(b'sleep 0.6',b'sleep 9')
        self.repin()
        self.a['prepare'](self.files)
        self.start()
        self.wait(lambda:(self.d/'agent.owner').exists())
        with redirect_stdout(io.StringIO()) as log:
            self.a['watch'](self.ssh,self.run_id,self.files,self.a['Display'](),True)
        self.assertIn('STOCK_RESTORE=confirmed',log.getvalue())
        self.assertNotIn('RAM_TRIAL_SAVED',log.getvalue())
        self.assertIn('RAM_OBSERVATION_SAVED',log.getvalue())
        self.assertFalse((self.d/'client.json').exists())

    def test_guardian_loss_of_controller(self):
        self.files['agent']=AGENT.replace(b'sleep 0.6',b'sleep 9')
        self.repin()
        self.start()
        self.wait(lambda:(self.d/'agent.owner').exists())
        pid=int((self.d/'owner').read_text().split()[0])
        self.assertIn(str(self.base).encode(),Path('/proc',str(pid),'cmdline').read_bytes())
        os.kill(pid,signal.SIGKILL)
        self.wait(lambda:(self.d/'guardian-result').exists() and not (self.root/'shm/jacob-independent-capture.lock').exists())
        self.assertEqual((self.d/'guardian-result').read_text().strip(),'confirmed')
        self.assertFalse((self.d/'client.json').exists())

    def test_reject_muted_before_stop(self):
        self.stage()
        (self.root/'gpio').write_text('0')
        with self.assertRaises(SystemExit):
            self.a['manage'](self.ssh,self.run_id,'trial',b'{}')
        self.assertFalse((self.root/'calls').exists())
        self.assertFalse((self.d/'client.json').exists())
        self.assertFalse((self.base/'kit/agent').exists())

    def test_changed_agent_before_start(self):
        self.stage()
        p=self.base/'kit/agent'
        p.chmod(0o700)
        p.write_bytes(b'changed')
        with self.assertRaises(SystemExit):
            self.a['manage'](self.ssh,self.run_id,'trial',b'{}')
        self.assertFalse((self.root/'calls').exists())
        self.assertFalse((self.d/'client.json').exists())


class Release(unittest.TestCase):
    def test_exact_published_player_capture_agent_and_scripts(self):
        a=load()
        info=json.loads((build.NATURAL/'switch3-ram-release.json').read_text())
        self.assertEqual(build.sha(ZIP.read_bytes()),info['termux_zip_sha256'])
        self.assertEqual(info['flash_kib'],0)
        self.assertFalse(info['hardware_verified'])
        entries,source,agent,capture,player=build.original()
        self.assertEqual(a['PINS']['pcm-output-armhf'],player)
        expected={'agent':agent,'capture':capture,**build.scripts(source)}
        for name,body in expected.items():
            self.assertEqual(a['PINS'][name],build.sha(body))
        self.assertEqual(source['guardian.sh'],expected['guardian.sh'])
        self.assertFalse(any(b'/etc/init.d' in v for v in expected.values() if v.startswith(b'#!/bin/sh')))
        self.assertEqual(a['RELEASE'],info['release'])

    def test_private_aliases_exact_only(self):
        a=load()
        light='devices.types.light.strip'
        lights={'backlight':[dict(id='a',type=light)],'backlight2':[dict(id='b',type=light)]}
        context={'devices':[dict(id='a',type=light,name='Лунная лента'),
                            dict(id='b',type=light,name='Белый кот'),
                            dict(id='c',type=light,name='Другой свет')]}
        words={'тихая комната':'backlight','люстра':'extra1','коридор':'extra3'}
        additions,_=a['name_updates'](lights,words,context)
        self.assertEqual(additions['тихую комнату'],'backlight')
        self.assertEqual(additions['лунную ленту'],'backlight')
        self.assertEqual(additions['белого кота'],'backlight2')
        self.assertEqual(additions['люстру'],'extra1')
        self.assertEqual(additions['свет в коридоре'],'extra3')
        self.assertNotIn('другой свет',additions)
        self.assertNotIn('подсветку',additions)
        self.assertNotIn('кот',additions)
        context['devices'][0]['name']='Белый кот'
        change,skipped=a['name_updates'](lights,words,context)
        self.assertGreater(skipped,0)
        self.assertNotIn('белого кота',change)
        self.assertNotIn('белый кот',change)

    def test_phone_only_inventory_and_observation_are_distinct(self):
        from recovery.verify_ram_receipt import compare
        a=load()
        info=json.loads((build.NATURAL/'switch3-ram-release.json').read_text())
        with zipfile.ZipFile(ZIP) as archive:
            sums=archive.read('DEVICE.sha256')
        for observation,confirmed in [(False,True),(True,True),(True,False)]:
            stock=b'STOCK_RESTORE=confirmed\n' if confirmed else b'STOCK_RESTORE=unconfirmed\n'
            kind='observation.json' if observation else 'outcome.json'
            extra={kind:b'synthetic','verification':stock,'light-results.json':b'{}\n','SHA256SUMS':sums}
            one=b''.join(line+b'\n' for line in sorted((sums+build.manifest(extra)).splitlines(),key=lambda x:x[66:]))
            phone=one+build.manifest({'MANIFEST.sha256':one,'install.py':a['installer_source']()})
            two=b''.join(line+b'\n' for line in sorted(phone.splitlines(),key=lambda x:x[66:]))
            args=[build.sha(extra[kind]),build.sha(extra['light-results.json']),build.sha(one),build.sha(two),15]
            matches=compare(*args,observation=observation,confirmed=confirmed)
            self.assertEqual(matches['PHONE.sha256'],two)
            self.assertEqual(build.sha(matches['SHA256SUMS']),info['release'])
            if observation:
                with self.assertRaises(ValueError):
                    compare(*args)
            for index in range(5):
                tampered=list(args)
                tampered[index]=14 if index==4 else '0'*64
                with self.assertRaises(ValueError):
                    compare(*tampered,observation=observation,confirmed=confirmed)


class Switch4Release(unittest.TestCase):
    def test_exact_agent_sources_guardian_and_phone(self):
        from recovery.verify_ram_receipt import compare, inventory
        folder=build.NATURAL
        archive=folder/'termux'/'Jacob-Switch4-RAM.zip'
        info=json.loads((folder/'switch4-ram-release.json').read_text())
        previous=json.loads((folder/'switch3-ram-release.json').read_text())
        self.assertEqual(info['flash_kib'],0)
        self.assertEqual(build.sha(archive.read_bytes()),info['termux_zip_sha256'])
        self.assertEqual({name for name,v in info['sha256'].items() if previous['sha256'][name]!=v},
                         {'agent','params.json'})
        with zipfile.ZipFile(archive) as z:
            files,pins,sums=build.unpack(z.read('__main__.py'))
            self.assertEqual(info['sha256'],pins)
            self.assertEqual(build.sha(sums),info['release'])
            self.assertEqual(build.sha(z.read('__main__.py')),info['installer_sha256'])
            self.assertIn(b'ACKNOWLEDGED',z.read('source/natural/switch.go'))
            self.assertIn(b'STRIP_REPLY_MISMATCH',z.read('source/natural/dialogue.go'))
        a=runpy.run_path(str(archive))['main'].__globals__
        self.assertNotIn('не отправлена',a['light_help']('GROUP1_OFF_ACKNOWLEDGED'))
        self.assertIn('Яндекс',a['light_help']('GROUP1_OFF_ALREADY'))
        result,lights=map(build.sha,[b'synthetic',b'{}\n'])
        one=inventory({**pins,'SHA256SUMS':build.sha(sums),'outcome.json':result,
                       'verification':build.sha(b'STOCK_RESTORE=confirmed\n'),'light-results.json':lights})
        two=inventory({**pins,'SHA256SUMS':build.sha(sums),'outcome.json':result,
                       'verification':build.sha(b'STOCK_RESTORE=confirmed\n'),'light-results.json':lights,
                       'MANIFEST.sha256':build.sha(one),'install.py':info['installer_sha256']})
        args=[result,lights,build.sha(one),build.sha(two),15]
        self.assertEqual(compare(*args,version='switch4')['PHONE.sha256'],two)
        with self.assertRaises(ValueError):
            compare(*args)
