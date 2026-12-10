#!/usr/bin/env python3
"""Patch only CURRENT installed R4diag's pinned hash for a NEW independent follow-up ELF.

No edit to legacy R4 controller, input config, recovery, first-turn capture,
cloud client or playback. Refuse an unexpected, partial or repeated patch.
"""
from pathlib import Path
import re
import sys

OLD = "c2630d446f5afde6d3701fce6b923f39484ba2c12073a1928fc5ab3cd9667f5b"
ANCHOR = "verify_binary jacob_followup_capture "
MUST = (
    'd="$stage/v2-dialogue-trial-r4diag"',
    'bin_dir="$stage/v2-binaries-r4diag"',
    'JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4diag.sh" detached "$stage"',
    'R4DIAG_CONFIG_FAIL_CONTEXT',
)

def patch(s: str, new_sha: str) -> str:
    if re.fullmatch(r"[a-f0-9]{64}", new_sha) is None or new_sha == OLD:
        raise ValueError("invalid or unchanged follow-up digest")
    for required in MUST:
        if s.count(required) != 1:
            raise ValueError("unexpected installed R4diag controller: " + required)
    old_line = ANCHOR + OLD
    new_line = ANCHOR + new_sha
    if s.count(old_line) != 1 or s.count(ANCHOR) != 1:
        raise ValueError("unexpected, already patched, or ambiguous follow-up pin")
    fixed = s.replace(old_line, new_line, 1)
    if fixed.count(new_line) != 1 or fixed.count(ANCHOR) != 1:
        raise ValueError("follow-up hash patch did not apply exactly")
    if len(fixed) != len(s):
        raise ValueError("unexpected controller length change")
    return fixed

def main():
    if len(sys.argv) != 4:
        raise SystemExit("usage: patch_followup_digest.py ORIGINAL OUTPUT NEW_SHA")
    source, dest = map(Path, sys.argv[1:3])
    if not source.is_file() or source.is_symlink() or dest.exists() or dest.is_symlink():
        raise SystemExit("bad source/destination paths")
    data = patch(source.read_text(encoding="utf-8"), sys.argv[3])
    with dest.open("x", encoding="utf-8") as f:
        f.write(data)
    dest.chmod(0o700)
    print("R4DIAG_FOLLOWUP_SHA_PIN_PATCHED_CONTROLLER_ONLY")

if __name__ == "__main__":
    main()
