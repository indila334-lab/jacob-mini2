"""Offline regression comparison. Requires the cached Go 1.27.5 build toolchain."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from natural.ram.build import NATURAL, build_agent, manifest, sha, unpack

KITS = {
    'Switch6': 'c1d08fac01b5186b096218439b1b601c2f4b8c5f50f1a5732b503472b2736a8a',
    'Cue': '5adcaae9a331c65fb516d5caa8c27b9e0412a75f8cc850e96765ef7654dd2cd1',
    'Hear': '959d62bf9de459efbc90391a547617f8e253259ae8c76c3501ba7e234e1e683a',
}
WAIT01 = 'e92fb58617466f0a0d9279124c1000adae719cb199c5e6baf98da2f339afa183'


def timer(path, expected):
    app = runpy.run_path(str(path))['delayed'].__globals__
    for result in ('REQUEST_ON', 'REQUEST_OFF', 'REQUEST_CANCEL', None):
        elapsed = 0
        calls = []

        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        def send(folder, archive, plan, receipt, ready):
            advance(3)
            if ready():
                calls.append(elapsed)

        receipt = dict(end=result, turns=1) if result else None
        with patch.dict(app, clock=lambda: elapsed), patch('time.sleep', side_effect=advance), redirect_stdout(io.StringIO()):
            app['delayed'](send, None, None, None, receipt, lambda: True, 0)
        if result in ('REQUEST_ON', 'REQUEST_OFF'):
            assert calls == [expected]
        else:
            assert not calls and elapsed == 0


def compare():
    if not __debug__:
        raise RuntimeError("Run without -O so that integrity checks are enabled")
    previous = None
    os.environ.update(GOPROXY='off', GOTOOLCHAIN='local', GOWORK='off')
    for name, pin in KITS.items():
        data = (NATURAL/'termux'/f'Jacob-{name}-RAM.zip').read_bytes()
        assert sha(data) == pin
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            items = {k: archive.read(k) for k in archive.namelist()}
        assert items.pop('SHA256SUMS') == manifest(items)
        _, pins, sums = unpack(items['__main__.py'])
        assert sums == items['DEVICE.sha256']
        if previous:
            prev, old = previous
            assert set(pins) == set(prev)
            changed = {k for k in pins if pins[k] != prev[k]}
            assert changed == ({'capture'} if name == 'Cue' else {'agent'})
            for k in ('group_light.py', 'light_map.py', 'handoff.py', 'source/natural/cloud.go',
                      'source/natural/session.go', 'source/natural/keyword.go', 'source/natural/wake/jacob.f32'):
                assert items[k] == old[k], k
        previous = pins, items
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for key, body in items.items():
                if key.startswith('source/natural/') and key.endswith(('.go','.mod','.sum','.f32','.q16')):
                    target = folder/key.removeprefix('source/natural/')
                    target.parent.mkdir(exist_ok=True, parents=True)
                    target.write_bytes(body)
            assert sha(build_agent(folder, folder/'agent')) == pins['agent']
            wait = folder/'timer.py'
            if name == 'Switch6':
                wait = NATURAL/'termux/Jacob-Wait.py'
                assert sha(wait.read_bytes()) == WAIT01
            else:
                wait.write_bytes(items['wait_phone.py'])
            timer(wait, 30 if name == 'Switch6' else 10)
            print(name, 'ARM agent rebuilt and timer verified', flush=True)
            shutil.copyfile(HERE/'chandelier_test.go', folder/'compare_test.go')
            cases = (
                'TestArchivedChandelier', 'TestFreshQuestionNoReplay', 'TestInvitation',
                'TestVoiceRecoveryAfterTimeoutOrEmptyReply', 'TestFirstPostCueWord',
                'TestInvitationTailAloneIsNotAQuestion', 'TestFirstWordMixedWithInvitationTail',
            )
            subprocess.run(
                ['go', 'test', '-count=1', '-run', '^(' + '|'.join(cases) + ')$', '-v', '.'],
                env=dict(os.environ, ARCHIVE=name, JACOB_TEST_ONSET='', JACOB_TEST_CUES=''), cwd=folder, check=True,
            )


if __name__ == '__main__':
    compare()
