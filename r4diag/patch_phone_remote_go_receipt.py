#!/usr/bin/env python3
"""R4diag Termux runner post-Go-upgrade SHA receipt; local, exactly one line.

The PREEXISTING phone Go payload SHA/check in check_local_payload MUST stay
unchanged. Only check_remote_diag's *installed* Go digest is updated. This literal
matches the escaped Bash \" inside the existing remote SSH command.
No device writes, no secrets/log content; does not execute --live.
"""
from pathlib import Path
import re
import sys

NEW="1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387"
OLD_LINE=r"""  test \"\$(sha256sum '$bin/jacob-auto-connector-arm' | cut -d ' ' -f 1)\" = '$go_sha';"""
NEW_LINE=OLD_LINE.replace("= '$go_sha';",f"= '{NEW}';")
KEEP=(
    b'check_local_payload(){',
    b'[ "$(shasum "$go_file")" = "$go_sha" ]',
    b'old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5',
    b"fail remote_diag_integrity",
    b"check_remote_diag(){",
    b'--verify',
    b'--live',
    b'old_pcm_sha=937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2',
)

def patch_bytes(data:bytes)->bytes:
    old=OLD_LINE.encode("ascii")
    new=NEW_LINE.encode("ascii")
    if data.count(old)!=1:
        raise ValueError(f"expected exactly one unmodified remote Go check, found {data.count(old)}")
    if data.count(new)>0:
        raise ValueError("new remote Go receipt already exists")
    if not all(token in data for token in KEEP):
        raise ValueError("unrecognized Termux script or missing original R4 safeguards")
    src_lines=data.splitlines(keepends=True)
    target_idx=[i for i,line in enumerate(src_lines) if line.rstrip(b"\r\n")==old]
    if len(target_idx)!=1:
        raise ValueError("remote Go check must occupy one complete line")
    idx=target_idx[0]
    # Require the anchor to be inside the actual check_remote_diag function,
    # before its R4DIAG_REMOTE_VERIFIED receipt, not in staging code.
    first=data.index(b"check_remote_diag(){")
    end=data.index(b"echo R4DIAG_REMOTE_VERIFIED",first)
    pos=data.index(old)
    if not first<pos<end:
        raise ValueError("Go digest check is outside the actual remote integrity verifier")
    out=data.replace(old,new,1)
    if out.replace(new,old,1)!=data:
        raise AssertionError("altered non-Go phone script bytes")
    if not all(token in out for token in KEEP):
        raise AssertionError("damaged pre-existing safeguards")
    return out

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: patch_phone_remote_go_receipt.py ORIGINAL_RUNNER SEPARATE_NEW_RUNNER")
    src,dst=map(Path,args[1:])
    if not src.is_file() or src.is_symlink() or dst.exists() or src.resolve()==dst.resolve():
        raise SystemExit("R4DIAG_GOPHONE_REFUSE_UNEXPECTED_INPUT_OUTPUT")
    orig=src.read_bytes()
    updated=patch_bytes(orig)
    dst.write_bytes(updated)
    dst.chmod(0o600)
    print("R4DIAG_GOPHONE_ONE_REMOTE_GO_SHA_CHANGED=yes")
    print("R4DIAG_GOPHONE_LOCAL_GO_PAYLOAD_SHA_UNTOUCHED=yes")
    print("R4DIAG_GOPHONE_R2_R3_R4_GUARDS_UNTOUCHED=yes")
    print("R4DIAG_GOPHONE_NO_DEVICE_WRITE=yes")

if __name__=="__main__":
    main(sys.argv)
