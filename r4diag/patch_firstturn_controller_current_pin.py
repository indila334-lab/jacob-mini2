#!/usr/bin/env python3
"""R2/R3/R4-compatible first-turn pin rotation for the EXISTING R4diag controller.

The current binary SHA must first be verified against the active controller's
own pin. Changes precisely one digest and no executable logic. No device I/O.
"""
from pathlib import Path
import re
import sys

PATTERN = re.compile(
    r"(?m)^[ \t]*verify_binary[ \t]+jacob_stream_capture[ \t]+"
    r"([a-f0-9]{64})(?![a-f0-9])"
)
HEXDIGEST = re.compile(r"[a-f0-9]{64}\Z")

def patch(original: str, current_digest: str, replacement_digest: str) -> str:
    if not HEXDIGEST.fullmatch(current_digest) or not HEXDIGEST.fullmatch(replacement_digest):
        raise ValueError("invalid digest")
    if current_digest == replacement_digest:
        raise ValueError("already installed; refusing blind replacement")
    pins = list(PATTERN.finditer(original))
    if len(pins) != 1:
        raise ValueError("expected exactly one active first-turn verification pin")
    pin = pins[0]
    if pin.group(1) != current_digest:
        raise ValueError("active controller SHA does not match installed first-turn SHA")
    start, end = pin.span(1)
    updated = original[:start] + replacement_digest + original[end:]
    if updated[:start] != original[:start] or updated[start + 64:] != original[end:]:
        raise AssertionError("unexpected controller byte change")
    if len(updated) != len(original) or len(PATTERN.findall(updated)) != 1:
        raise AssertionError("controller structure changed")
    return updated

def main(args):
    if len(args) != 5:
        raise SystemExit(
            "usage: patch_firstturn_controller_current_pin.py CURRENT_CONTROLLER "
            "NEW_CONTROLLER CURRENT_FIRSTMIC_SHA256 NEW_FIRSTMIC_SHA256"
        )
    src, dst = map(Path, args[1:3])
    if not src.is_file() or src.is_symlink() or dst.exists() or src.resolve() == dst.resolve():
        raise SystemExit("refuse unexpected input/output files")
    source = src.read_bytes()
    result = patch(source.decode("utf-8"), args[3], args[4]).encode("utf-8")
    dst.write_bytes(result)
    dst.chmod(0o600)
    print("R4DIAG_FIRSTMIC_PIN_MATCHES_CURRENT_BINARY=yes")
    print("R4DIAG_FIRSTMIC_CONTROLLER_ONLY_ONE_SHA_REPLACED=yes")
    print("R4DIAG_FIRSTMIC_CONTROLLER_ORIGINAL_PRESERVED=yes")

if __name__ == "__main__":
    main(sys.argv)
