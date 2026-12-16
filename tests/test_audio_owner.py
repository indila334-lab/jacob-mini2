"""Use only synthetic procfs and an unopened dummy PCM node."""
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROLES = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'natural/termux/Jacob-Audio-Roles.py'))


class AudioOwner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.script = ROLES['OWNER'].replace('/proc/', tmp.name+'/proc/').replace('/dev/snd/', tmp.name+'/snd/')
        self.shell = [os.environ['JACOB_TEST_BUSYBOX'], 'sh'] if os.getenv('JACOB_TEST_BUSYBOX') else ['sh']

    def put(self, path, data):
        entry = self.root / path
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(data+'\n')
        return entry

    def run_probe(self):
        def snapshot():
            return {p: (p.read_bytes(),p.stat().st_mtime_ns) for p in self.root.rglob('*') if p.is_file()}
        before = snapshot()
        raw = subprocess.check_output(self.shell+['-c',self.script])
        self.assertEqual(snapshot(),before)
        return ROLES['clean'](raw, True).splitlines()

    def test_named_thread_and_distinct_service(self):
        self.put('proc/asound/card0/pcm0c/sub0/status','owner_pid   : 231')
        self.put('proc/231/status','Name: private\nTgid:\t23')
        self.put('proc/231/comm','private')
        self.put('proc/23/comm','maind')
        self.put('proc/23/task/231/comm','IoTworker')
        self.put('proc/2/comm','quasar_launcher')
        self.put('proc/2/task/22/comm','MatterLoop')
        node = self.put('snd/pcmC0D0c','unused')
        fd = self.root/'proc/23/fd/4'
        fd.parent.mkdir(parents=True)
        fd.symlink_to(node)
        self.assertEqual(self.run_probe(), ['capture=maind/thread/held','holder=maind',
                                            'iot=maind/held','matter=launcher/not_seen'])

    def test_leader_no_match_and_stale_owner(self):
        self.put('proc/asound/card0/pcm0c/sub0/status','owner_pid : 25')
        self.put('proc/25/status','Tgid: 25')
        self.put('proc/25/comm','private')
        self.put('proc/asound/card1/pcm0c/sub0/status','owner_pid : 26')
        self.put('proc/asound/card2/pcm0c/sub0/status','closed')
        self.put('snd/pcmC0D0c','unused')
        self.assertEqual(self.run_probe(), ['capture=closed','capture=other/leader/not_seen','capture=unknown',
                                            'holder=not_seen','iot=not_seen','matter=not_seen'])

    def test_ssh_mode_and_output_filter(self):
        self.put('alice-mini2-phone','unused')
        self.put('jacob-r4diag/r4diag-phone.sh','-p 2222 root@10.0.0.2 ')
        command = ROLES['connection'](self.root,True)
        self.assertIn('-oStrictHostKeyChecking=yes', command)
        self.assertLess(len(command[-1].encode()),9000)
        raw = b'holder=maind\ncapture=maind/thread/held\niot=not_seen\nmatter=not_seen\n'
        for bad in (raw+b'holder=private\n', raw+b'pid=12\n', raw.split(b'\n',1)[1], b''):
            with self.assertRaises(ValueError):
                ROLES['clean'](bad,True)
