#!/usr/bin/env python3
"""Materialize OBSERVE-only R5 stop-to-STT / read-error timestamp probe.

Only patches a temporary, SHA-pinned R5 Go compilation directory. It MUST NOT
change r5/auto-connector-r4diag.go, R4diag binaries, any device path, or stock
services. No PCM, transcripts, credentials, or remote JSON logged.
"""
from pathlib import Path
import subprocess
import sys

BASE="r5/auto-connector-r4diag.go"
MARKERS=("LAST_OPUS_SENT_MS", "INPUT_STOP_SENT_MS", "BACKEND_READ_ERROR_MS")
PATCHES=(
    # This happens after the final Opus frame was sent successfully.
    ('     mark("INPUT_END_"+strings.ToUpper(reason))\n',
     '     stamp("LAST_OPUS_SENT")\n'
     '     mark("INPUT_END_"+strings.ToUpper(reason))\n'),
    # A LOCAL websocket write succeeded, NOT an ACK from XiaoZhi.
    ('    mark("INPUT_STOP_SENT")\n',
     '    mark("INPUT_STOP_SENT")\n'
     '    stamp("INPUT_STOP_SENT")\n'),
    # The receiver just returned an error; close status remains reported
    # separately by the trusted transport. No error strings, payloads, or audio.
    ('   if ev.e!=nil{\n'
     '    // Do not collapse a network EOF into "no speech". A close without STT\n',
     '   if ev.e!=nil{\n'
     '    if explicitEnd{stamp("BACKEND_READ_ERROR")}\n'
     '    // Do not collapse a network EOF into "no speech". A close without STT\n'),
)
def inject(text):
    if any('stamp("'+marker.removesuffix("_MS")+'")' in text for marker in MARKERS):
        raise ValueError("R5_STOP_EOF_ALREADY_INSTRUMENTED")
    changed=text
    for old,new in PATCHES:
        if changed.count(old)!=1:
            raise ValueError("R5_STOP_EOF_UNEXPECTED_BASELINE_ANCHOR")
        changed=changed.replace(old,new,1)
    if rollback(changed)!=text:
        raise AssertionError("R5_STOP_EOF_UNRELATED_TRANSPORT_CHANGE")
    for marker in MARKERS:
        if changed.count('stamp("'+marker.removesuffix('_MS')+'")')!=1:
            raise AssertionError("R5_STOP_EOF_MISSING_UNIQUE_MARKER")
    return changed

def rollback(text):
    for old,new in reversed(PATCHES):
        if text.count(new)!=1:
            raise ValueError("R5_STOP_EOF_ROLLBACK_MISMATCH")
        text=text.replace(new,old,1)
    return text

def inject_tests(text):
    # Strengthen two REAL mock-WebSocket tests, never edit the pinned R4 tests.
    before_good='for _,want:=range []string{"INPUT_STOP_SENT","SOURCE_RELEASE_TRIGGER_INPUT_END","SOURCE_RELEASE_ACK","TTS_START_MS="}{'
    after_good='for _,want:=range []string{"LAST_OPUS_SENT_MS=","INPUT_STOP_SENT","INPUT_STOP_SENT_MS=","SOURCE_RELEASE_TRIGGER_INPUT_END","SOURCE_RELEASE_ACK","STT_MS=","TTS_START_MS="}{'
    before_eof='  "INPUT_NUMERIC_MEAN=0","INPUT_STOP_SENT","SOURCE_RELEASE_ACK",\n  "BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=","BACKEND_UNEXPECTED_EVENT_KIND=error"}{'
    after_eof='  "INPUT_NUMERIC_MEAN=0","INPUT_STOP_SENT","LAST_OPUS_SENT_MS=","INPUT_STOP_SENT_MS=","SOURCE_RELEASE_ACK",\n  "BACKEND_READ_ERROR_MS=","BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=","BACKEND_UNEXPECTED_EVENT_KIND=error"}{'
    for old,new in [(before_good,after_good),(before_eof,after_eof)]:
        if text.count(old)!=1: raise ValueError("R5_STOP_EOF_TEST_ANCHOR_MISMATCH")
        text=text.replace(old,new,1)
    return text

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: prepare.py REPOSITORY_ROOT TEMP_GO_MODULE_DIR")
    root,dest=map(Path,args[1:])
    if not dest.is_dir() or dest.is_symlink() or not (root/BASE).is_file():
        raise SystemExit("R5_STOP_EOF_REFUSE_UNEXPECTED_PATH")
    # Uses existing source immutability validation / one-bit entrypoint selection.
    base_script=root/"r5/prepare-r5-source.py"
    subprocess.run([sys.executable,str(base_script),str(root),str(dest)],check=True)
    main_path=dest/"main.go"
    tests_path=dest/"auto-connector_test.go"
    if not main_path.is_file() or main_path.is_symlink() or not tests_path.is_file() or tests_path.is_symlink():
        raise SystemExit("R5_STOP_EOF_REFUSE_SYMLINK_OR_MISSING_OUTPUT")
    original=main_path.read_text()
    instrumented=inject(original)
    test_original=tests_path.read_text()
    test_instrumented=inject_tests(test_original)
    main_path.write_text(instrumented)
    tests_path.write_text(test_instrumented)
    print("R5_STOP_EOF_ONLY_TEMP_GO_ADAPTER_PATCHED=yes")
    print("R5_STOP_EOF_NO_AUDIO_TEXT_OR_SECRET_LOGS=yes")
    print("R5_STOP_EOF_R4_WORKING_BASELINE_UNCHANGED=yes")
    print("R5_STOP_EOF_TIMESTAMP_ORIGIN=listen.start")

if __name__=="__main__":
    main(sys.argv)
