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

    def test_reject_corrupt_or_muted_before_stop(self):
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
