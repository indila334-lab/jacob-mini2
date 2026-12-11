#!/usr/bin/env python3
"""Offline exact Go digest rotation in PHONE REMOTE integrity verifier only.

The local payload go_sha and original R4 old_go_sha are NEVER changed.
Works only on the already-patched physical owner's escaped-Bash script.
"""
from pathlib import Path
import re
import sys

HEX=re.compile(r"[a-f0-9]{64}\Z")
PREFIX=r"""  test \"\$(sha256sum '$bin/jacob-auto-connector-arm' | cut -d ' ' -f 1)\" = '"""
SUFFIX="';"
KEEP=(
    b"check_remote_diag(){",
    b"check_local_payload(){",
    b'[ "$(shasum "$go_file")" = "$go_sha" ]',
    b"old_go_sha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5",
    b"fail remote_diag_integrity",
    b"--verify",b"--live",
)
def patch(data:bytes, oldsha:str, newsha:str)->bytes:
    if not HEX.fullmatch(oldsha) or not HEX.fullmatch(newsha) or oldsha==newsha:
        raise ValueError("invalid or unchanged SHA256")
    old=(PREFIX+oldsha+SUFFIX).encode("ascii")
    new=(PREFIX+newsha+SUFFIX).encode("ascii")
    if data.count(old)!=1 or data.count(new)>0:
        raise ValueError("unexpected installed phone remote Go SHA or ambiguous controller")
    if any(v not in data for v in KEEP):
        raise ValueError("missing existing local payload/legacy R4 safeguards")
    lines=data.splitlines(keepends=True)
    if sum(line.rstrip(b"\r\n")==old for line in lines)!=1:
        raise ValueError("not a complete expected shell line")
    begin=data.index(b"check_remote_diag(){")
    end=data.index(b"echo R4DIAG_REMOTE_VERIFIED",begin)
    idx=data.index(old)
    if not begin<idx<end:
        raise ValueError("Go SHA check outside check_remote_diag")
    out=data.replace(old,new,1)
    if out.replace(new,old,1)!=data:
        raise AssertionError("altered non-Go phone script bytes")
    return out

def main(args):
    if len(args)!=5:
        raise SystemExit("usage: patch_phone_new_go_digest.py OLD_PHONE NEW_PHONE CURRENT_GO_SHA NEW_GO_SHA")
    source,dest=map(Path,args[1:3])
    if not source.is_file() or source.is_symlink() or source.resolve()==dest.resolve() or dest.exists():
        raise SystemExit("refuse non-regular source or existing output")
    original=source.read_bytes()
    updated=patch(original,args[3],args[4])
    dest.write_bytes(updated)
    dest.chmod(0o600)
    print("R4DIAG_GOINPUT_PHONE_REMOTE_ONLY_ONE_SHA_ROTATED=yes")
    print("R4DIAG_GOINPUT_PHONE_LOCAL_PAYLOAD_AND_LEGACY_UNCHANGED=yes")
    print("R4DIAG_GOINPUT_PHONE_NOT_INSTALLED=yes")
if __name__=="__main__":
    main(sys.argv)
