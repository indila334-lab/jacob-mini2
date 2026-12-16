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

    def test_name_is_prompted_before_notes_and_only_reminded_while_armed(self):
        a = self.app
        missed = 'ACTIVE\n1 ARMED\nBUTTON_AVAILABLE\nBOUNDARY_TG006_BLOCKED peak=2.89 required_gt=3.00\n'
        snapshots = iter(['ACTIVE\nTURN_1','ACTIVE\n1 ARMED\nBUTTON_AVAILABLE\nARMED',
                          missed+'ARMED',missed+'ARMED',missed+'VOICE 6 BUTTON\nBUTTON',
                          'ACTIVE\n8 READY\nVOICE 6 BUTTON\nVOICE 7 CUE_NOTES\nCUE_NOTES\nREADY',
                          'ACTIVE\n8 READY\nVOICE 10 QUESTION\nQUESTION','ENDED\nrestore=confirmed'])
        a['progress']=lambda *_:next(snapshots)
        with redirect_stdout(io.StringIO()) as out, patch('time.sleep',lambda *_:None),self.assertRaisesRegex(SystemExit,'confirmed'):
            a['monitor']([], '0'*24,{})
        text=out.getvalue()
        markers=('ЖДУ ИМЯ','До имени звука нет','Имя пока не распознано','Сработала средняя кнопка','Слушаю.','QUESTION')
        for marker in markers:
            self.assertEqual(text.count(marker),1,text)
        self.assertEqual([text.index(m) for m in markers], sorted(text.index(m) for m in markers))
        self.assertNotIn('2.89',text)

    def test_quiet_rearm_feedback_and_no_reordered_session(self):
        a=self.app
        samples=iter([
            'ACTIVE\n7 READY\nVOICE 3 NAME_PEAK=-6.70\nVOICE 4 BUTTON\nVOICE 5 RING_ON\nVOICE 6 CUE_NOTES\nREADY',
            'ACTIVE\n7 READY\nVOICE 8 QUESTION\nVOICE 9 INPUT_MS=240,2820,1200\nVOICE 10 END_PAUSE\nEND_PAUSE',
            'ACTIVE\n16 READY\nVOICE 11 REPLY_TIMEOUT\nVOICE 12 WAIT_NEW_QUESTION\nVOICE 13 RING_ON\n'
            'VOICE 14 CUE_LED\nCUE_LED\nREADY',
            'ACTIVE\n16 READY\nVOICE 17 SESSION_CHANGED\nVOICE 18 QUESTION\nVOICE 19 INPUT_MS=invalid\n'
            'VOICE 20 RECOGNIZED\nSESSION 17 SESSION_CHANGED\nRECOGNIZED',
            'ENDED\nrestore=confirmed'])
        a['progress']=lambda *args: next(samples)
        with redirect_stdout(io.StringIO()) as out, patch('time.sleep',lambda *_:None),self.assertRaisesRegex(SystemExit,'confirmed'):
            a['monitor']([], '0'*24,{})
        text=out.getvalue()
        self.assertIn('NAME_PEAK=-6.70',text)
        self.assertIn('начало 240 · отправлено 2820 · признаки речи 1200',text)
        self.assertNotIn('invalid',text)
        self.assertEqual(text.count('SESSION_CHANGED'),1)
        self.assertLess(text.index('WAIT_NEW_QUESTION'),text.index('Зелёное кольцо, без звука.'))
        self.assertLess(text.index('SESSION_CHANGED'),text.index('RECOGNIZED'))

    def test_switch_counts_are_private_and_not_a_success_receipt(self):
        samples=['VOICE 1 SWITCH_RESULT=GROUP,3,3,1,1,1,OFFLINE',
                 'VOICE 2 SWITCH_RESULT=GROUP,3,3,2,2,0,PRIVATE',
                 'VOICE 3 SWITCH_RESULT=DEVICES,2,3,7,9,0,OK',
                 'VOICE 4 SWITCH_RESULT=GROUP,3,3,3,3,0,MISSING']
        with redirect_stdout(io.StringIO()) as out:
            serial=self.app['report_voice'](samples,0)
            self.app['report_voice'](samples,serial)
        text=out.getvalue()
        self.assertEqual(serial,4)
        self.assertIn('подтверждений 1/3',text)
        self.assertIn('в нужном состоянии 1/3',text)
        self.assertIn('нет данных 1',text)
        self.assertNotIn('PRIVATE',text)
        self.assertNotIn('DEVICES',text)
        self.assertNotIn('VERIFIED',text)
        self.assertEqual(text.count('SWITCH_RESULT'),2)

    def test_numbered_lights_keep_direction_failures_and_one_summary(self):
        a = self.app
        first = ('ACTIVE\n1 READY\nVOICE 2 SWITCH_RESULT=GROUP1_ON,GROUP,3,3,3,3,0,OK\n'
                 'ACTION 3 GROUP1_ON_VERIFIED\n')
        second = ('VOICE 4 SWITCH_RESULT=GROUP2_ON,GROUP,3,3,0,0,0,OFFLINE\n'
                  'ACTION 5 GROUP2_ON_PARTIAL\nVOICE 6 SWITCH_RESULT=GROUP3_OFF,GROUP,2,2,2,2,0,OK\n'
                  'ACTION 7 GROUP3_OFF_VERIFIED\nACTION 8 GROUP1_ON_VERIFIED\n'
                  'ACTION 9 BACKLIGHT_OFF_ALREADY\nACTION 10 BACKLIGHT2_ON_CHECK_OFFLINE\n'
                  'ACTION 11 GROUP2_OFF_PRIVATE\nVOICE 12 SWITCH_RESULT=private_ON,GROUP,3,3,3,3,0,OK\n'
                  'VOICE 13 SWITCH_RESULT=GROUP0_ON,GROUP,3,3,3,3,0,OK\n'
                  'VOICE 14 SWITCH_RESULT=GROUP3_ON,GROUP,2,1,1,2,0,OK\n'
                  'VOICE 15 SWITCH_RESULT=STRIPS_OFF,DEVICES,2,1,1,2,0,OK\n'
                  'ACTION 16 GROUP3_ON_ACTION_NETWORK\n')
        polls=iter([first+'READY',first+second+'READY',first+second+'READY','SAVED\nfixture'])
        a['progress']=lambda *_:next(polls)
        saved=[]
        a['save_phone']=lambda *args:saved.append(args)
        with redirect_stdout(io.StringIO()) as out, patch('time.sleep',lambda *_:None):
            a['monitor']([], '0'*24, {})
        self.assertEqual(len(saved),1)
        text=out.getvalue()
        self.assertNotIn('private',text.lower())
        self.assertNotIn('GROUP0',text)
        self.assertNotIn('GROUP3_ON GROUP OK',text)
        self.assertEqual(text.count('LIGHT_SEEN'),1)
        before,summary=text.split('LIGHT_SEEN')
        self.assertIn('Группа 1 · включить',before)
        self.assertIn('Группа 3 · выключить',before)
        self.assertIn('Обе подсветки · выключить',before)
        self.assertEqual(before.count('SWITCH_RESULT GROUP2_ON GROUP OFFLINE'),1)
        self.assertEqual(before.count('SWITCH_RESULT'),4)
        for marker in ('GROUP1_ON_VERIFIED ×2','GROUP2_ON_PARTIAL','GROUP3_OFF_VERIFIED',
                       'GROUP2_ON GROUP OFFLINE · подтверждений 0/3 · состояние 0/3 · без данных 0',
                       'GROUP3_ON_ACTION_NETWORK','BACKLIGHT_OFF_ALREADY','BACKLIGHT2_ON_CHECK_OFFLINE'):
            self.assertIn(marker,summary)
        self.assertNotIn('GROUP2_ON_VERIFIED',text)
        self.assertNotIn('GROUP3_ON_VERIFIED',text)

    def test_distinct_switch3_failures_do_not_reinterpret_switch2(self):
        codes=('OFFLINE','UNREACHABLE','BUSY','NOTFOUND','POWER','MIXED')
        lines=['VOICE 1 SWITCH_RESULT=GROUP,3,3,0,0,0,OFFLINE']
        lines += [f'VOICE {n} SWITCH_RESULT=GROUP2_ON,GROUP,3,3,0,0,0,{code}'
                  for n,code in enumerate(codes,2)]
        observed={}
        with redirect_stdout(io.StringIO()) as out:
            self.app['report_voice'](lines,0,observed)
        text=out.getvalue()
        self.assertIn('Ранняя версия',text)
        self.assertEqual(text.count('вне сети'),1)
        self.assertEqual(len(observed),len(codes))
        for code in codes:
            self.assertIn('GROUP2_ON GROUP '+code,text)
        self.assertNotIn('VERIFIED',text)

    def test_resume_from_archive_never_guesses_old_group_numbers(self):
        a=self.app
        a['progress']=lambda *_:'SAVED\nfixture'
        a['save_phone']=lambda *_:None
        with redirect_stdout(io.StringIO()) as out:
            a['monitor']([], '0'*24, {})
        self.assertEqual(out.getvalue(),'')

    def test_voice_player_read_only_without_old_trial(self):
        a=self.app
        saved=self.root/'jacob-working/natural'/('baseline-'+a['VOICE_RUN'])
        saved.mkdir(parents=True)
        pcm=saved/'pcm-output-armhf'
        fixture=b'x'*875164
        a['PINS']['pcm-output-armhf']=a['digest'](fixture)
        pcm.write_bytes(fixture)
        initial=pcm.stat()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(a['baseline'](),fixture)
        self.assertIn('VOICE_PLAYER_VERIFIED=1',out.getvalue())
        self.assertEqual(initial.st_mode,pcm.stat().st_mode)
        self.assertEqual(initial.st_mtime_ns,pcm.stat().st_mtime_ns)
        self.assertEqual([pcm],list(saved.iterdir()))
        pcm.write_bytes(b'z'*875164)
        with self.assertRaises((ValueError,FileNotFoundError)):
            a['baseline']()
