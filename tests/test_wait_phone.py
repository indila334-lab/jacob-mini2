"""A virtual clock for the optional phone delay around the released Switch6."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import os
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import test_switch6 as fixture

SCRIPT = fixture.ROOT / 'termux/Jacob-Wait.py'


class WaitPhone(unittest.TestCase):
    def setUp(self):
        self.app = runpy.run_path(str(SCRIPT))['trial'].__globals__
        self.elapsed = 0
        self.enterContext(patch.dict(self.app, clock=lambda:self.elapsed))
        self.log = self.enterContext(redirect_stdout(StringIO()))
        self.receipt = dict(run='1'*24, end='REQUEST_OFF', turns=1)
        self.posts = []

    def sleep(self, seconds):
        self.elapsed += seconds

    def send(self, folder, archive, plan, receipt, ready):
        self.sleep(3)
        if ready():
            self.posts.append(self.elapsed)

    def invoke(self, ready=lambda: True):
        with patch('time.sleep',side_effect=self.sleep):
            self.app['delayed'](self.send,None,None,None,self.receipt,ready,0)

    def test_exactly_one_after_grace(self):
        self.invoke()
        self.assertEqual(self.posts,[30])
        self.assertIn('HANDOFF_DELAY',self.log.getvalue())

    def test_archive_time_included(self):
        for elapsed in (2, 14, 23):
            self.elapsed = elapsed
            self.posts.clear()
            self.invoke()
            self.assertEqual(self.posts,[max(30, elapsed + 3)])

    def test_first_confirmation_survives_later_poll(self):
        from types import SimpleNamespace
        run = self.receipt['run']
        hook = SimpleNamespace(after_restore=self.send)
        def simulated():
            manage(None,run,'poll')
            self.sleep(7)
            manage(None,run,'poll')
            self.sleep(1)
            for _ in range(2):
                hook.after_restore(None,None,None,self.receipt,lambda:True)
        fake = Mock(return_value='SAVED\nreceipt\ndigest\nSTOCK_RESTORE=confirmed')
        with patch.dict(simulated.__globals__,manage=fake),patch('time.sleep',side_effect=self.sleep):
            self.app['trial'](simulated,hook)
            self.assertIs(simulated.__globals__['manage'],fake)
        self.assertEqual(self.posts,[30])

    def test_confirmed_on_stop_or_unrelated_run_never_sends(self):
        from types import SimpleNamespace
        hook = SimpleNamespace(after_restore=self.send)
        def simulated():
            manage(None,self.receipt['run'],'stop')
            manage(None,'unrelated','poll')
            hook.after_restore(None,None,None,self.receipt,lambda:True)
        fake = Mock(return_value='SAVED\nreceipt\ndigest\nSTOCK_RESTORE=confirmed')
        with patch.dict(simulated.__globals__,manage=fake),patch('time.sleep',side_effect=self.sleep):
            self.app['trial'](simulated,hook)
        self.assertEqual(self.posts,[])

    def test_expired_while_checking(self):
        def slow():
            self.sleep(31)
            return True
        self.invoke(slow)
        self.assertFalse(self.posts)
        self.assertIn('BOUNDARY_WAIT01_BLOCKED',self.log.getvalue())

    def test_suspended_phone(self):
        self.sleep = lambda seconds:setattr(self,'elapsed',120)
        self.invoke()
        self.assertFalse(self.posts)
        self.assertIn('BOUNDARY_WAIT01_BLOCKED',self.log.getvalue())

    def test_stopped_or_unconfirmed(self):
        for receipt in (None, dict(end='REQUEST_CANCEL',turns=1),dict(end='REQUEST_ON',turns=2)):
            self.receipt = receipt
            self.invoke()
        self.assertFalse(self.posts)
        self.assertEqual(self.elapsed,0)

    def test_stock_lost(self):
        self.invoke(lambda:False)
        self.assertFalse(self.posts)

    def test_interrupt(self):
        self.sleep = Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            self.invoke()
        self.assertFalse(self.posts)

    def test_tampered_zip(self):
        with tempfile.TemporaryDirectory() as d,patch('pathlib.Path.home',return_value=Path(d)):
            (Path(d)/fixture.ZIP.name).write_bytes(b'bad')
            with self.assertRaisesRegex(SystemExit,'SWITCH6_KIT_ERROR'):
                self.app['main']()

    def test_resume_never_calls_trial(self):
        with patch('pathlib.Path.home',return_value=fixture.ZIP.parent), \
                patch.object(sys,'argv',[str(SCRIPT),'--resume','1'*24]), \
                patch.object(sys,'path',sys.path.copy()),patch('runpy.run_path') as resume, \
                patch.dict(self.app,trial=Mock(side_effect=AssertionError)):
            self.app['main']()
            resume.assert_called_once_with(str(fixture.ZIP),run_name='__main__')

    def test_actual_phone_modules(self):
        t = fixture.Chandelier()
        self.addCleanup(t.doCleanups)
        t.setUp()
        shutil.copyfile(fixture.ZIP,t.a['HOME']/fixture.ZIP.name)
        t.model.files['agent']=t.model.files['agent'].replace(b'REQUEST_ON',b'REQUEST_OFF')
        t.model.repin()
        before = t.handoff.after_restore
        # Accelerate only the countdown. Poll the model controller in real time.
        import time
        real_sleep = time.sleep
        def pause(seconds):
            if seconds >= 2:
                self.sleep(seconds)
            else:
                real_sleep(seconds)
        with patch('time.sleep',side_effect=pause),patch.object(sys,'argv',[str(fixture.ZIP),'--trial','--chandelier']), \
                patch.object(t.a['secrets'],'token_hex',side_effect=lambda n:'1'*(n*2)):
            self.app['trial'](t.a['main'],t.handoff)
        self.assertIs(t.handoff.after_restore,before)
        t.invoke('--resume',t.model.run_id)
        self.assertEqual(t.posts,[False])
        self.assertEqual(t.model.flash,t.model.snapshot())
        text = self.log.getvalue()
        self.assertLess(text.index('STOCK_RESTORE=confirmed'),text.index('HANDOFF_DELAY'))
        self.assertIn('Подтверждено 3/3',text)


@unittest.skipUnless(os.getenv('JACOB_WAIT_REAL') == '1',
                     'opt in to a wall-clock run with JACOB_WAIT_REAL=1')
class RealTimeWait(unittest.TestCase):
    """Time the original HTTP call independently of the launcher display."""

    def check_run(self, interrupt):
        import http.client
        import signal
        import threading
        import time

        t = fixture.Chandelier()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.model.files['agent'] = t.model.files['agent'].replace(b'REQUEST_ON', b'REQUEST_OFF')
        t.model.repin()
        received, posted = [], []
        manage = t.a['manage']
        transport = http.client.HTTPSConnection.return_value
        request = transport.request

        def measure(*args, **kwargs):
            result = manage(*args, **kwargs)
            if result.startswith('SAVED\n') and 'STOCK_RESTORE=confirmed' in result and not received:
                received.append(time.monotonic())
                if interrupt:
                    timer = threading.Timer(5, os.kill, args=(os.getpid(),signal.SIGINT))
                    self.addCleanup(timer.cancel)
                    timer.start()
            return result

        def record(method, *args, **kwargs):
            if method == 'POST':
                posted.append(time.monotonic())
            return request(method,*args,**kwargs)

        app = runpy.run_path(str(SCRIPT))
        with patch.dict(t.a,manage=measure), patch.object(transport,'request',record), \
                patch.object(sys,'argv',[str(fixture.ZIP),'--trial','--chandelier']), \
                patch.object(t.a['secrets'],'token_hex',side_effect=lambda n:'1'*(n*2)), \
                redirect_stdout(StringIO()) as out:
            app['trial'](t.a['main'],t.handoff)
            t.invoke('--resume',t.model.run_id)
        self.assertEqual(len(received),1)
        self.assertEqual(t.model.snapshot(),t.model.flash)
        if interrupt:
            self.assertIn('Остановлено.',out.getvalue())
            self.assertEqual(posted,[])
        else:
            self.assertEqual(t.posts,[False])
            self.assertEqual(len(posted),1)
            elapsed = posted[0]-received[0]
            print(f'WAIT01 measured {elapsed:.6f} seconds to one POST')
            self.assertGreaterEqual(elapsed,30)
            self.assertLess(elapsed,31)

    def test_ctrl_c(self):
        self.check_run(True)

    def test_deadline(self):
        self.check_run(False)
