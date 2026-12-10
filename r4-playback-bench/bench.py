#!/usr/bin/env python3
"""R4-only host ALSA error-stage bench, no real device/network/credentials."""
from pathlib import Path
import os
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "local-playback" / "pcm-output.c"


def diagnostic_copy(src):
    """Produce R4-only instrumented copy; R3/production source remains byte-identical."""
    patches = (
        ('    int rc = 0;\n', '    int rc = 0;\n    const char *failure_stage = "input";\n    size_t frames_accepted = 0;\n'),
        ('            rc = a->open(&pcm, device, 0, 0);',
         '            failure_stage = "open";\n            rc = a->open(&pcm, device, 0, 0);'),
        ('            rc = a->params(pcm, 2, 3, 2, 48000, 0, 100000);',
         '            failure_stage = "params";\n            rc = a->params(pcm, 2, 3, 2, 48000, 0, 100000);'),
        ('            long n = a->write(pcm, buf + off*4, count - off);',
         '            failure_stage = "write";\n            long n = a->write(pcm, buf + off*4, count - off);'),
        ('            off += (size_t)n;', '            off += (size_t)n;\n            frames_accepted += (size_t)n;'),
        ('    rc = a->drain(pcm);',
         '    failure_stage = "drain";\n    rc = a->drain(pcm);'),
        ('    fprintf(stderr, "ALSA playback: %s\\n", a->error(rc));',
         '    fprintf(stderr, "R4_PLAYBACK_FAILURE_STAGE=%s RC=%d FRAMES_ACCEPTED=%zu\\n", failure_stage, rc, frames_accepted);\n'
         '    fprintf(stderr, "ALSA playback: %s\\n", a->error(rc));'),
    )
    for old, new in patches:
        count = src.count(old)
        if count != 1:
            raise RuntimeError(f"Patch anchor count {count}: {old[:55]}")
        src = src.replace(old,new)
    return src


def compile_bench(folder):
    source = diagnostic_copy(SOURCE.read_text())
    instrumented = folder/'pcm-output-r4.c'
    instrumented.write_text(source)
    subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror',str(instrumented),'-ldl','-o',str(folder/'r4-player')],check=True)
    subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra','-Werror',str(HERE/'mock_alsa.c'),'-o',str(folder/'libasound.so.2')],check=True)


def run_case(folder, name, *, paused=False, fail_write=False, fail_drain=False, slow_limit=None, empty=False):
    pcm = bytes((i % 251 for i in range(48000*4))) if not empty else b''
    trace = folder / f'{name}.trace'
    capture = folder / f'{name}.raw'
    env=os.environ.copy()
    env.update(LD_LIBRARY_PATH=str(folder), R4_MOCK_TRACE=str(trace), R4_MOCK_PCM_CAPTURE=str(capture))
    if slow_limit is not None: env['R4_MOCK_XRUN_AFTER_MS']=str(slow_limit)
    if fail_write: env['R4_MOCK_FAIL_WRITE']='1'
    if fail_drain: env['R4_MOCK_FAIL_DRAIN']='1'
    p = subprocess.Popen([str(folder/'r4-player'),'--play-stdin','default'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    if paused:
        p.stdin.write(pcm[:19200]); p.stdin.flush()
        time.sleep(0.35)
        try:
            p.stdin.write(pcm[19200:]); p.stdin.flush()
        except BrokenPipeError:
            pass
        try: p.stdin.close()
        except BrokenPipeError: pass
        out=p.stdout.read(); err=p.stderr.read(); p.wait()
    else:
        out,err = p.communicate(pcm)
    text=trace.read_text() if trace.exists() else ''
    out=out.decode(); err=err.decode()
    if name=='normal':
        assert p.returncode==0 and 'PCM_PLAYBACK_DRAINED_FRAMES=48000' in out
        assert capture.read_bytes()==pcm
        assert 'DRAIN_OK' in text and 'DROP' not in text
        print('R4_BENCH_NORMAL_FULL_PCM_AND_DRAIN_PASS')
    elif name=='empty':
        assert p.returncode!=0 and 'PCM_PLAYBACK_DRAINED_FRAMES=' not in out and 'OPEN' not in text
        print('R4_BENCH_EMPTY_DOES_NOT_OPEN_ALSA_PASS')
    elif name in ('write_epipe','pause_epipe'):
        assert p.returncode!=0 and 'R4_PLAYBACK_FAILURE_STAGE=write RC=-32' in err,err
        assert 'PCM_PLAYBACK_DRAINED_FRAMES=' not in out and 'DRAIN_OK' not in text
        assert 'WRITE_EPIPE' in text
        print('R4_BENCH_'+name.upper()+'_STAGE_WRITE_PASS')
    elif name=='drain_epipe':
        assert p.returncode!=0 and 'R4_PLAYBACK_FAILURE_STAGE=drain RC=-32' in err,err
        assert 'PCM_PLAYBACK_DRAINED_FRAMES=' not in out and 'DRAIN_EPIPE' in text
        print('R4_BENCH_DRAIN_EPIPE_STAGE_DRAIN_PASS')
    else: raise ValueError(name)


def main():
    with tempfile.TemporaryDirectory(prefix='r4-alsa-host-only-') as name:
        folder=Path(name)
        compile_bench(folder)
        run_case(folder,'normal')
        run_case(folder,'empty',empty=True)
        run_case(folder,'write_epipe',fail_write=True)
        run_case(folder,'drain_epipe',fail_drain=True)
        run_case(folder,'pause_epipe',paused=True,slow_limit=200)
        print('R4_HOST_BENCH_5_OF_5_PASS')

if __name__=='__main__': main()
