#!/usr/bin/env python3
"""Materialize isolated R5 Go entrypoint from the EXACT physically proven R4diag.

Never changes connector/ nor touches Mini 2. Source uses pinned Git blob SHAs,
not current repository HEAD's possibly unrelated telemetry. Refuse mismatches.
"""
import pathlib
import subprocess
import sys

R4_GO_BLOB="825ad137e1c15ca51f0cdfd2d52716ed566fee87"
R4_DEVICE_BLOB="1cac5541ce62a7b6af7ca432a0d19d492ebdb652"
R4_TEST_BLOB="990e5d7b93d5cc502fe12e1d95b3c756087cb7b6"
OLD_MAIN="err=runDeviceDialogue()"
NEW_MAIN="err=runDeviceDialogueR5()"

def blob(path):
    return subprocess.check_output(["git","hash-object",str(path)],text=True).strip()

def validate_source(root):
    root=pathlib.Path(root)
    for path,sha in [
        ("r5/auto-connector-r4diag.go",R4_GO_BLOB),
        ("connector/device-dialogue.go",R4_DEVICE_BLOB),
        ("r5/auto-connector-r4diag_test.go",R4_TEST_BLOB),
    ]:
        f=root/path
        if not f.is_file() or f.is_symlink() or blob(f)!=sha:
            raise ValueError(f"R5_BASELINE_MISMATCH {path} (expected immutable blob {sha})")
    r5=(root/"r5/device-dialogue-r5.go").read_text()
    if not r5.startswith("package main") or r5.count("func runDeviceDialogueR5()error{")!=1:
        raise ValueError("R5_ABSENT_OR_WRONG_DEVICE_ADAPTER")
    for marker in ('JACOB_R5_MAX_TURNS','JACOB_R5_SESSION_OPEN_COUNT=1',
                   'source.release(c)','player.drain(ctx)'):
        if marker not in r5: raise ValueError("R5_LOST_LIFECYCLE_ANCHOR "+marker)
    if "yes_two_turns" in r5 or "v2-binaries-r4diag" in r5:
        raise ValueError("R5_LEGACY_NAMESPACE_LEAK")
    return True

def patch_main(content):
    if content.count(OLD_MAIN)!=1 or NEW_MAIN in content:
        raise ValueError("R5_MAIN_ENTRY_UNRECOGNIZED")
    out=content.replace(OLD_MAIN,NEW_MAIN,1)
    if out.replace(NEW_MAIN,OLD_MAIN,1)!=content:
        raise AssertionError("unexpected Go main modification")
    return out

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: prepare-r5-source.py REPOSITORY_ROOT PREPARED_ADAPTER_DIR")
    root,dest=map(pathlib.Path,args[1:])
    validate_source(root)
    if not dest.is_dir():
        raise SystemExit("R5_ADAPTER_DIR_MISSING")
    for src,name,change in [
        ("r5/auto-connector-r4diag.go","main.go",True),
        ("r5/auto-connector-r4diag_test.go","auto-connector_test.go",False),
        ("r5/device-dialogue-r5.go","device-dialogue.go",False),
        ("r5/device-dialogue-r5_test.go","device-dialogue-r5_test.go",False),
        ("r5/ready-sideband.go","ready-sideband.go",False),
        ("r5/ready-sideband_test.go","ready-sideband_test.go",False),
        ("connector/device-dialogue_test.go","device-dialogue_test.go",False),
    ]:
        path=dest/name
        text=(root/src).read_text()
        if change:text=patch_main(text)
        if path.exists() and path.is_symlink():
            raise SystemExit("R5_REFUSE_SYMLINK_OUTPUT")
        path.write_text(text)
    print("R5_EXACT_WORKING_R4_GO_SOURCE_BLOB_VERIFIED=yes")
    print("R5_SEPARATE_ENTRYPOINT_ONLY=yes")
    print("R5_R4_GO_AND_DEVICE_SOURCE_UNMODIFIED=yes")
if __name__=="__main__":
    main(sys.argv)
