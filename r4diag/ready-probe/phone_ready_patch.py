#!/usr/bin/env python3
"""Offline review-only patch for the exact user's R4diag Termux runner.

Do not deploy until the new Rust ELF emits JACOB_FOLLOWUP_LISTENING_READY,
and user runner content has been inspected. This tool cannot change device.
Input and output are local files only. It refuses ambiguous or unknown anchors.
"""
from pathlib import Path
import sys

OLD = b"JACOB_FOLLOWUP_ARMED"
NEW = b"JACOB_FOLLOWUP_LISTENING_READY"
PROMPT = "ВТОРОЙ ВОПРОС БЕЗ".encode("utf-8")
IMPORTANT = (
    b"R4DIAG_WAITING_FOR_FIRST_MIC",
    b"JACOB_STREAM_WAKE",
    b"--verify",
    b"--live",
)

def patch(data: bytes) -> bytes:
    if data.count(OLD) != 1:
        raise ValueError(f"expected exactly one ARMED wait marker, got {data.count(OLD)}")
    if data.count(NEW) != 0:
        raise ValueError("runner already uses ready marker; refusing double patch")
    marker_line = next(line.strip() for line in data.splitlines() if OLD in line)
    if (marker_line.startswith(b"#") or b"echo " in marker_line or
        not any(word in marker_line for word in (b"grep", b"await", b"wait"))):
        raise ValueError("ARMED marker not in a recognized readiness wait")
    if data.count(PROMPT) != 1:
        raise ValueError("second question prompt anchor missing or ambiguous")
    if not all(token in data for token in IMPORTANT):
        raise ValueError("unknown runner version / missing essential control anchors")
    patched = data.replace(OLD, NEW, 1)
    if patched.replace(NEW, OLD, 1) != data:
        raise AssertionError("patch altered anything other than one event string")
    return patched

def main(args):
    if len(args) != 3:
        raise SystemExit("usage: phone_ready_patch.py LOCAL_EXISTING_SCRIPT LOCAL_NEW_OUTPUT")
    src, dest = map(Path, args[1:])
    if src.resolve() == dest.resolve() or dest.exists() or src.is_symlink() or not src.is_file():
        raise SystemExit("source must be a regular file; output must be separate and absent")
    original = src.read_bytes()
    updated = patch(original)
    # This file is a REVIEW artifact only: do not make executable or invoke --live.
    dest.write_bytes(updated)
    dest.chmod(0o600)
    print("R4_READY_PHONE_PROMPT_PATCH=one_exact_marker")
    print("R4_READY_PHONE_SCRIPT_ORIGINAL_PRESERVED=yes")
    print("R4_READY_PHONE_NOT_INSTALLED=yes")

if __name__ == "__main__":
    main(sys.argv)
