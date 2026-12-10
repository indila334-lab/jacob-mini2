#!/usr/bin/env python3
"""R4diag-only repair: launch the same isolated controller in detached mode.

Owner's original ZIP prepared d/bin/guardian for R4diag but left the old R4
controller path in the nohup/setsid invocation. Do not edit checks, secrets,
stock Alice, or any of the original R3/R4 files.

This script performs an exact, one-occurrence source patch in a fresh file.
"""
from pathlib import Path
import sys

OLD = ('JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" '
       'detached "$stage" </dev/null >"$d/controller.log" 2>&1 &')
NEW = ('JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4diag.sh" '
       'detached "$stage" </dev/null >"$d/controller.log" 2>&1 &')
REQUIRED = (
    'd="$stage/v2-dialogue-trial-r4diag"',
    'bin_dir="$stage/v2-binaries-r4diag"',
    '/v2-guardian-r4diag.sh',
    'R4DIAG_CONFIG_FAIL_CONTEXT',
    'r4diag_config_failure launch',
    'r4diag_config_failure detached',
)

def repair(source: str) -> str:
    if source.count(OLD) != 1 or source.count(NEW) != 0:
        raise ValueError("unexpected or already-correct detached launcher")
    for marker in REQUIRED:
        if marker not in source:
            raise ValueError("expected installed R4diag instrumented source marker missing: " + marker)
    fixed = source.replace(OLD, NEW, 1)
    if OLD in fixed or fixed.count(NEW) != 1:
        raise ValueError("R4 detached target survived repair")
    if fixed.count('>"$d/controller.log" 2>&1 &') != 1:
        raise ValueError("unexpected detached log redirection")
    if len(fixed) != len(source) + len(NEW) - len(OLD):
        raise ValueError("unexpected source length change")
    return fixed

def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: fix_detached_target.py ORIGINAL_CONTROLLER NEW_CONTROLLER")
    src, dst = map(Path, sys.argv[1:])
    if not src.is_file() or src.is_symlink() or dst.exists() or dst.is_symlink():
        raise SystemExit("unexpected source/destination file")
    original = src.read_text(encoding="utf-8")
    fixed = repair(original)
    with dst.open("x", encoding="utf-8") as f:
        f.write(fixed)
    dst.chmod(0o700)
    print("R4DIAG_FIXED_DETACHED_TARGET_R4DIAG_ONLY")
    print("R4DIAG_ORIGINAL_R4_CONTROLLER_UNTOUCHED")

if __name__ == "__main__":
    main()
