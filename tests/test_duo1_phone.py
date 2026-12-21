"""Public inputs only. No account, SSH, network or audio access."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from tools import prepare_duo1_phone as phone


class Phone(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_exact_player(self):
        player = Path('duo1/pcm-output-armhf').read_bytes()
        self.assertEqual(len(player), 875164)
        self.assertEqual(hashlib.sha256(player).hexdigest(), phone.PLAYER[1])

    def test_config(self):
        output = io.StringIO()
        inputs = ['sample', 'dummy', 'wss://example.invalid/', 'test-only']
        with patch('getpass.getpass', side_effect=inputs), contextlib.redirect_stdout(output):
            phone.configure()
        self.assertEqual(output.getvalue(), 'LOCAL_CONFIG_CREATED\n')
        p = self.home/'xiaozhi_response.json'
        self.assertEqual(json.loads(p.read_bytes())['websocket']['token'], inputs[-1])
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        with self.assertRaises(ValueError):
            phone.configure()

    def test_invalid(self):
        with patch('getpass.getpass', side_effect=['a','b','http://example.invalid','c']):
            with self.assertRaises(ValueError):
                phone.configure()
        self.assertFalse(list(self.home.iterdir()))

    def test_no_overwrite(self):
        dest = self.home/'Jacob-Duo1-RAM.zip'
        dest.write_bytes(b'old')
        with self.assertRaises(ValueError):
            phone.fetch(phone.DUO, save=True)
        self.assertEqual(dest.read_bytes(), b'old')

    def test_bad_download(self):
        with patch('urllib.request.urlopen', return_value=io.BytesIO(b'incomplete')):
            with self.assertRaises(ValueError):
                phone.fetch(phone.DUO, save=True)
        self.assertFalse(list(self.home.iterdir()))

    def test_address(self):
        with patch('builtins.input', return_value='203.0.113.1'), self.assertRaises(ValueError):
            phone.address()
        local = '.'.join(map(str, (192,168,0,9)))
        with patch('builtins.input', return_value=local):
            phone.address()
        p = self.home/'jacob-r4diag/r4diag-phone.sh'
        self.assertEqual(p.read_text(), f'# Duo1 address only -p 2222 root@{local}\n')
        self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        with self.assertRaises(ValueError):
            phone.address()
