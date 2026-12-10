#!/usr/bin/env python3
"""R4-only bounded prebuffer experiment. Host/mock only; no real ALSA device."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/"local-playback"/"pcm-output.c"
CANDIDATE=ROOT/"pcm-output-r4-buffered.c"
MOCK=ROOT/"mock_alsa.c"

def check_build(tmp):
    cc=["cc","-O2","-Wall","-Wextra","-Werror"]
    subprocess.run(cc+[str(BASE),"-ldl","-o",str(tmp/"old")],check=True)
    subprocess.run(cc+[str(CANDIDATE),"-ldl","-o",str(tmp/"new")],check=True)
    subprocess.run(cc+["-shared","-fPIC",str(MOCK),"-o",str(tmp/"libasound.so.2")],check=True)

def execute(tmp, label, player, frames, chunks, *, pause=0.35, gap=200,
            fail_write=False, fail_drain=False):
    data=bytes(i%251 for i in range(frames*4))
    trace=tmp/(label+".trace")
    captured=tmp/(label+".pcm")
    env=os.environ.copy()
    env.update(LD_LIBRARY_PATH=str(tmp),
               R4_MOCK_TRACE=str(trace),
               R4_MOCK_PCM_CAPTURE=str(captured),
               R4_MOCK_XRUN_AFTER_MS=str(gap))
    if fail_write: env["R4_MOCK_FAIL_WRITE"]="1"
    if fail_drain: env["R4_MOCK_FAIL_DRAIN"]="1"
    proc=subprocess.Popen([str(tmp/player),"--play-stdin","default"],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
    try:
        index=0
        for n in chunks:
            part=data[index:index+n]
            assert len(part)==n,(label,index,n,len(part))
            proc.stdin.write(part); proc.stdin.flush()
            index+=n
            if index<len(data) and pause:
                time.sleep(pause)
        assert index==len(data),(label,index,len(data))
    except BrokenPipeError:
        pass
    try:proc.stdin.close()
    except BrokenPipeError:pass
    output=proc.stdout.read().decode()
    err=proc.stderr.read().decode()
    proc.wait(timeout=12)
    return dict(rc=proc.returncode,output=output,err=err,
                trace=trace.read_text() if trace.exists() else "",
                got=captured.read_bytes() if captured.exists() else b"",
                expected=data)

def success(x,frames):
    assert x["rc"]==0,x
    assert x["output"].strip()==f"PCM_PLAYBACK_DRAINED_FRAMES={frames}",x
    assert x["got"]==x["expected"],(len(x["got"]),len(x["expected"]))
    assert "DRAIN_OK" in x["trace"] and "DROP" not in x["trace"],x["trace"]

def failed(x,stage=None):
    assert x["rc"]!=0,x
    assert "PCM_PLAYBACK_DRAINED_FRAMES=" not in x["output"],x
    assert "DRAIN_OK" not in x["trace"],x["trace"]
    if stage: assert "R4_PLAYBACK_FAILURE_STAGE="+stage in x["err"],x["err"]

def run():
    with tempfile.TemporaryDirectory(prefix="r4-jitter-host-only-") as dirname:
        tmp=Path(dirname)
        check_build(tmp)
        f=48000
        # The unbuffered stream starts playback with 100ms; the producer
        # then pauses 350ms, which fake ALSA labels XRUN on the next write.
        a=execute(tmp,"old_startup_pause","old",f,[19200,f*4-19200])
        failed(a)
        assert "WRITE_EPIPE" in a["trace"],a
        print("R4_JITTER_LEGACY_STARTUP_PAUSE_REPRO_PASS")

        # New version accumulates >=500ms PCM (or EOF) before opening ALSA.
        b=execute(tmp,"new_startup_pause","new",f,[19200,f*4-19200])
        success(b,f)
        assert b["trace"].startswith("OPEN"),b["trace"]
        print("R4_JITTER_BUFFERED_STARTUP_PAUSE_FULL_PCM_PASS")

        # Small 200ms reply: EOF flushes even though prebuffer<500ms.
        c=execute(tmp,"short_reply","new",9600,[9600*4],pause=0)
        success(c,9600)
        print("R4_JITTER_SHORT_REPLY_DRAIN_PASS")

        # First 500ms already reached ALSA before a later long stall.
        # This version must fail safely: prebuffer is NOT universal cure.
        d=execute(tmp,"late_pause","new",f,[96000,f*4-96000])
        failed(d,"write")
        assert "WRITE_EPIPE" in d["trace"],d["trace"]
        print("R4_JITTER_LATE_PAUSE_FAIL_CLOSED_PASS")

        e=execute(tmp,"write_epipe","new",9600,[9600*4],pause=0,fail_write=True)
        failed(e,"write")
        print("R4_JITTER_FORCED_WRITE_EPIPE_FAIL_CLOSED_PASS")

        g=execute(tmp,"drain_epipe","new",9600,[9600*4],pause=0,fail_drain=True)
        failed(g,"drain")
        print("R4_JITTER_FORCED_DRAIN_EPIPE_FAIL_CLOSED_PASS")

        h=execute(tmp,"empty","new",0,[],pause=0)
        failed(h,"prebuffer")
        assert "OPEN" not in h["trace"],h["trace"]
        print("R4_JITTER_EMPTY_NEVER_OPENS_ALSA_PASS")

        # Streaming input with no gap must preserve exact sample bytes.
        i=execute(tmp,"one_second_contiguous","new",f,[f*4],pause=0)
        success(i,f)
        print("R4_JITTER_CONTIGUOUS_FULL_PCM_PASS")
        print("R4_JITTER_BENCH_8_OF_8_PASS")

if __name__=="__main__":run()
