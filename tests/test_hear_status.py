"""Read-only, no speaker, credentials or live services required."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'natural/termux'
SCRIPT = ROOT/'Jacob-Hear-Status.py'
READ = runpy.run_path(str(SCRIPT))


class ReadHear(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.kit = self.home/'Jacob-Hear-RAM.zip'
        shutil.copyfile(ROOT/self.kit.name,self.kit)
        self.enterContext(patch('pathlib.Path.home', return_value=self.home))
        self.run_id = 'e'*24
        self.rel = runpy.run_path(str(self.kit))['RELEASE']
        self.base = self.home/('jacob-ram.'+self.run_id)
        self.d = self.base/'work'
        self.d.mkdir(parents=True)
        (self.base/'release').write_text(self.rel+'\n')
        for k,v in {'state':'OFFLINE','go-exit':'6','cue':'CUE_NOTES','finished':'','exit':'1','phone':'sentinel'}.items():
            (self.d/k).write_text(v+'\n')
        folder = self.home/'jacob-working/natural/ram'/('observation-'+self.run_id)
        folder.mkdir(parents=True)
        self.receipt = folder/'observation.json'
        self.receipt.write_text(json.dumps(dict(accepted=False,diagnostic=['JACOB_ERROR=agent_exit'],
                                               release=self.rel,run=self.run_id),sort_keys=True)+'\n')

    def check_read(self):
        def snapshot():
            return {p:(p.stat().st_mtime_ns,p.read_bytes()) for p in self.home.rglob('*') if p.is_file()}
        before = snapshot()
        def exchange(argv, **kwargs):
            self.assertEqual(argv[:-1],['fake-ssh'])
            cmd = shlex.split(argv[-1])[2]
            self.assertNotIn('client.json',cmd)
            self.assertNotIn('trial.sh',cmd)
            self.assertNotIn('control.log',cmd)
            self.assertEqual(kwargs['input'],b'')
            script = 'set -eu\nbase='+shlex.quote(str(self.base))+'\n'+cmd[cmd.index('v=$base/kit'):]
            return self.execute(script,kwargs)
        original = runpy.run_path
        def local_kit(*a,**kw):
            app = original(*a,**kw)
            app['connection'] = lambda host:['fake-ssh']
            return app
        with patch.object(runpy,'run_path',local_kit),patch.object(subprocess,'run',exchange),redirect_stdout(io.StringIO()) as out:
            READ['main'](self.run_id)
        self.assertEqual(before,snapshot())
        return out.getvalue()

    run_process = staticmethod(subprocess.run)
    def execute(self, script, kwargs):
        tool = os.getenv('JACOB_TEST_BUSYBOX')
        return self.run_process(([tool,'sh'] if tool else ['sh'])+['-c',script],**kwargs)

    def test_terminal(self):
        self.assertIn('exit=6 state=OFFLINE cue=CUE_NOTES',self.check_read())
        (self.d/'state').write_text('SOURCE_RELEASE_ACK')
        self.assertIn('SOURCE_RELEASE_ACK',self.check_read())

    def test_missing_and_running(self):
        (self.d/'finished').unlink()
        self.assertIn('Нет отметки',self.check_read())
        self.base.rename(self.home/'unrelated')
        self.assertIn('уже нет',self.check_read())

    def test_unknown_stays_private(self):
        for k in ('state','go-exit','cue'):
            (self.d/k).write_text('private data')
        self.assertIn('exit=unknown state=unknown cue=unknown',self.check_read())
        with self.assertRaises(ValueError):
            READ['report']('exit=6\nstate=OFFLINE\ncue=CUE_NOTES\nprivate')

    def test_wrong_id_and_receipt(self):
        self.receipt.write_text('{}')
        with patch.object(subprocess,'run') as ssh:
            for run in (self.run_id,'a'*24,'bad'):
                with self.assertRaises((ValueError,FileNotFoundError)):
                    READ['main'](run)
            ssh.assert_not_called()
