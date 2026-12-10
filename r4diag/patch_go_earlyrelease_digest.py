#!/usr/bin/env python3
"""Pin only R4diag's Go connector digest, exact known binary receipt and source.

Never install or execute code on Mini 2. Refuse an unknown R4diag controller.
"""
from pathlib import Path
import re
import sys

OLD = "22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5"
FOLLOWUP = "d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3"
FIRST = "56eb3279d684bc96a8dab67cdbd59a45a18976bad3c27146c602c06f570439ad"
LAUNCHER = "dbb5b5be27ac9ffde7f0d114b80e63f11e419c6fd2b920aa2c299e2da11681f9"
PLAYER = "937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2"
LINE = f"verify_binary jacob-auto-connector-arm {OLD}"
REQUIRED = [
    f"verify_binary jacob_followup_capture {FOLLOWUP}",
    f"verify_binary jacob_stream_capture {FIRST}",
    f"verify_binary launch-one-turn-armhf {LAUNCHER}",
    f"verify_binary pcm-output-armhf {PLAYER}",
    "JACOB_V2_RESTORE=stock_processes_and_config_verified",
    "stock_config && stock_up",
]

def patch(original: str,new_digest: str) -> str:
    if re.fullmatch(r"[a-f0-9]{64}",new_digest) is None or new_digest == OLD:
        raise ValueError("invalid or identical new connector SHA256")
    if original.count(LINE)!=1:
        raise ValueError("unexpected Go connector digest or ambiguous active controller")
    for item in REQUIRED:
        if original.count(item)!=1:
            raise ValueError(f"unrecognized controller guard: {item[:65]}")
    old_line=LINE
    new_line=f"verify_binary jacob-auto-connector-arm {new_digest}"
    if original.count(new_line)!=0:
        raise ValueError("new digest already appears in controller")
    updated=original.replace(old_line,new_line,1)
    if updated.replace(new_line,old_line,1)!=original:
        raise AssertionError("patch altered other controller bytes")
    return updated

def main(args):
    if len(args)!=4:
        raise SystemExit("usage: patch_go_earlyrelease_digest.py ORIGINAL_CONTROLLER NEW_SEPARATE_CONTROLLER NEW_BINARY_SHA256")
    src,dst=map(Path,args[1:3])
    if not src.is_file() or src.is_symlink() or dst.exists() or src.resolve()==dst.resolve():
        raise SystemExit("source must exist and output must be new separate file")
    original=src.read_bytes()
    text=original.decode("utf-8")
    new=patch(text,args[3]).encode()
    dst.write_bytes(new)
    dst.chmod(0o600)
    print("R4DIAG_GO_EARLYRELEASE_PIN_ONLY_GO=verified")
    print("R4DIAG_GO_EARLYRELEASE_FIRST_CAPTURE_AND_FOLLOWUP_UNCHANGED=yes")
    print("R4DIAG_GO_EARLYRELEASE_ORIGINAL_CONTROLLER_PRESERVED=yes")

if __name__=="__main__":
    main(sys.argv)
