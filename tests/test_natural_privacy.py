"""Non-device tests of the exact bundled installer namespace and private data paths."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from natural.bundle import package


class LocalOnly(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=self.root=Path(tmp.name)
        script=root/'installer.py'
        script.write_text(package(b'fixture',b'capture',fixture=True))
        a=self.app={'__name__':'fixture','__file__':str(script)}
        exec(compile(script.read_text(),str(script),'exec'),a)
        a['HOME']=root
        a['connection']=lambda *_:self.fail('unexpected SSH')
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for p in self.root.rglob('*'):
            if p.is_dir() and not p.is_symlink():p.chmod(0o700)

    def test_voice_progress_without_stale_prompts_or_false_disconnect(self):
        a = self.app
        missed = ('ACTIVE\n6 READY\nVOICE 2 NAME\nVOICE 7 QUESTION\nVOICE 8 EMPTY_STT\n'
                  'ACTION 11 VOLUME_VERIFIED=100\nREADY')
        updates = iter([
            'ACTIVE\n1 ARMED\nBUTTON_AVAILABLE\nARMED',
            missed, missed,
            'ACTIVE\n12 READY\nVOICE 8 EMPTY_STT\nACTION 13 VOLUME_VERIFIED=100\nREADY',
            'ACTIVE\n12 READY\nVOICE 14 LINK_REUSED\nVOICE 15 QUESTION\nVOICE 16 RECOGNIZED\n'
            'VOICE 17 SPEAKING\nVOICE 18 PLAYBACK_DRAINED\nVOICE 19 PRIVATE_FIXTURE\nCOMPLETED_1',
            'ENDED\nVOICE 18 PLAYBACK_DRAINED\nrestore=confirmed'])
        a['progress'] = lambda *_: next(updates)
        with redirect_stdout(io.StringIO()) as out, patch('time.sleep',lambda *_:None), self.assertRaisesRegex(SystemExit,'confirmed'):
            a['monitor']([], '0'*24, {})
        text = out.getvalue()
        for marker in ('NAME', 'EMPTY_STT', 'LINK_REUSED', 'RECOGNIZED', 'SPEAKING',
                       'PLAYBACK_DRAINED', 'VOLUME_VERIFIED=100%', 'Слушаю.'):
            self.assertEqual(text.count(marker), 1, text)
        self.assertEqual(text.count('QUESTION'), 2)
        for marker in ('SOCKET_CLOSED', 'Связь прервалась', 'PRIVATE_FIXTURE'):
            self.assertNotIn(marker, text)

    def test_native_digest_never_seeded(self):
        a=self.app
        with patch('secrets.choice',side_effect=['зелёный','лист']),redirect_stdout(io.StringIO()):
            data=a['make_probe'](False)
        self.assertEqual(set(data),{'salt','digest','mode'})
        self.assertEqual(data['digest'],hashlib.sha256((data['salt']+' зеленый лист').encode()).hexdigest())
        self.assertNotIn('лист',a['ASK'])
        self.assertNotIn('зел',a['ASK'])
        self.assertFalse((self.root/'.config').exists())

    def test_explicit_notes_only(self):
        a=self.app
        notes=self.root/'.config/jacob-mini2/notes.json'
        with patch('sys.stdout',io.StringIO()), patch('sys.stdout.isatty',return_value=True):
            a['private_notes'](self.root,'notes')
        self.assertFalse(notes.exists())
        a['private_input']=lambda msg:'private-note-example'
        with redirect_stdout(io.StringIO()) as out:
            a['private_notes'](self.root,'remember')
        self.assertNotIn('private-note-example',out.getvalue())
        record=json.loads(notes.read_bytes())
        key=next(iter(record))
        self.assertEqual(record[key],'private-note-example')
        self.assertEqual(notes.stat().st_mode & 0o777,0o600)
        with patch('sys.stdout',io.StringIO()) as out, patch('sys.stdout.isatty',return_value=True):
            a['private_notes'](self.root,'notes')
            self.assertIn('private-note-example',out.getvalue())
        a['private_input']=lambda msg:'x'*8192
        with self.assertRaises(SystemExit):
            a['private_notes'](self.root,'remember')
        self.assertEqual(json.loads(notes.read_bytes()),record)
        with redirect_stdout(io.StringIO()):
            for mode in (False,True):
                self.assertNotIn('private-note-example',json.dumps(a['make_probe'](mode)))
        with patch('builtins.input',return_value=key),redirect_stdout(io.StringIO()):
            a['private_notes'](self.root,'forget_note')
        self.assertFalse(notes.exists())

    def test_shared_preflight_and_separate_receipts(self):
        a=self.app
        files={'agent.gz':b'placeholder','capture':b'source','pcm-output-armhf':b'output'}
        a['PINS']={k:a['digest'](data) for k,data in files.items()}
        files['SHA256SUMS']=a['manifest'](files)
        a['RELEASE']=a['digest'](files['SHA256SUMS'])
        prepared=a['prepare_phone'](files)
        self.assertEqual(a['saved_player'](prepared),b'output')
        self.assertEqual(a['baseline'](),b'output')
        copies=[]
        with redirect_stdout(io.StringIO()):
            for i in range(10):
                run=f'{i:024x}'
                outcome=json.dumps(dict(run=run,release=a['RELEASE'],turns=1,end='IDLE',trigger='NAME',
                    check='',light_changes='000000',extra_changes=0,context_limits=0,other_ends=0,
                    new_sessions=0,after_limit=0))
                stock='mode=trial go=0 stock=confirmed'
                stored={**files,'outcome.json':(outcome+'\n').encode(),'verification':(stock+'\n').encode()}
                lines=['SAVED',outcome,stock,a['digest'](a['manifest'](stored))]
                a['save_phone'](files,run,lines)
                folder=self.root/'jacob-working/natural'/('baseline-'+run)
                self.assertTrue((folder/'install.py').samefile(prepared/'install.py'))
                self.assertTrue((folder/'agent.gz').samefile(prepared/'agent.gz'))
                self.assertEqual(a['saved_player'](folder),b'output')
                copies.append(folder)
            self.assertEqual(len({(p/'outcome.json').stat().st_ino for p in copies}),10)
            prepared.rename(prepared.with_name('offline'))
            self.assertEqual(a['saved_player'](copies[0]),b'output')

    def test_link_fallback_and_integrity(self):
        a=self.app
        files={'agent.gz':b'placeholder'}
        folder=a['prepare_phone'](files)
        with patch('os.link',side_effect=PermissionError),redirect_stdout(io.StringIO()) as out:
            a['publish_private'](self.root/'copy',files,folder)
        self.assertIn('PHONE_COPY=full',out.getvalue())
        self.assertFalse((folder/'agent.gz').samefile(self.root/'copy/agent.gz'))
        with self.assertRaises(ValueError):
            a['publish_private'](self.root/'copy',{'agent.gz':b'bad'},folder)

    def test_android_without_os_link(self):
        import types
        a=self.app
        files={'agent.gz':b'placeholder'}
        folder=a['prepare_phone'](files)
        a['os']=types.SimpleNamespace(**{k:v for k,v in vars(os).items() if k!='link'})
        for i,link in enumerate((None,NotImplementedError,TypeError)):
            if link:
                def unsupported(*args,**kwargs):raise link
                a['os'].link=unsupported
            dest=self.root/('copy-'+str(i))
            with redirect_stdout(io.StringIO()) as out:
                a['publish_private'](dest,files,folder)
            self.assertIn('PHONE_COPY=full',out.getvalue())
            self.assertFalse((folder/'agent.gz').samefile(dest/'agent.gz'))
            self.assertEqual((dest/'agent.gz').read_bytes(),files['agent.gz'])
