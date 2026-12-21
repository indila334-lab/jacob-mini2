#!/usr/bin/env python3
"""Recreate only the verified House 3 phone cache. Never contacts the speaker."""
import argparse
import ast
import base64
import hashlib
import io
import os
from pathlib import Path
import tarfile
import tempfile
import zipfile

ARCHIVE = 'e872747b343cc471bd320cb3d6fd47436f45d0e46927257cc6e0184779c4a8b2'
RELEASE = '320a3c5668a6faff8cdc3bb2e7ff4daa59eb494ffec6321c09c3a9eb75642f30'
INSTALLER = '0375b1756987ca4a14fd06a67ea80e12b8f50f434306c7397ca1a60ce1586ee6'
PINS = {
    'agent': '5abeffe56adc339d184794b96537acfe40893030b2849f103098cf5cfa8e0dd7',
    'house.sh': 'be9b4904cd860bbf7d3c0c80623836361c85f61a7110c31ba1c606c38325be61',
    'pcm-output-armhf': '0948f9ffda5ca75d44a4d9a4ce410abdbe6f68653a20dab750f38da12a30267c',
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def verified(data, expected, label):
    if sha(data) != expected:
        raise ValueError(f'SHA-256 mismatch: {label}')
    return data

def manifest(items):
    return ''.join(f'{sha(data)}  {name}\n' for name, data in sorted(items.items())).encode()

def read_base(path):
    raw = verified(path.read_bytes(), ARCHIVE, path.name)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        installer = verified(archive.read('__main__.py'), INSTALLER, 'House 3 installer')
    package = next(n.value for n in ast.parse(installer.decode()).body
                   if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == 'PACKED')
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(ast.literal_eval(package))), mode='r:gz') as tar:
        parts = {}
        for name in ('agent', 'house.sh'):
            member = tar.getmember(name)
            if not member.isfile():
                raise ValueError(f'not a regular member: {name}')
            parts[name] = verified(tar.extractfile(member).read(), PINS[name], name)
    return installer, parts

def publish(parts):
    parent = Path.home()
    for name in ('jacob-working', 'natural', 'ram', 'kits', RELEASE):
        parent /= name
        if parent.is_symlink():
            raise ValueError(f'refusing symbolic link: {parent}')
        parent.mkdir(mode=0o700, exist_ok=True)
        if not parent.is_dir() or parent.stat().st_uid != os.getuid():
            raise ValueError(f'not a local directory owned by the Termux user: {parent}')
    dest = parent / INSTALLER
    if dest.is_symlink():
        raise ValueError('refusing symbolic link at House 3 cache destination')
    if dest.exists():
        if not dest.is_dir() or set(p.name for p in dest.iterdir()) != parts.keys() or not all(
            (dest / name).is_file() and not (dest / name).is_symlink()
            and (dest / name).read_bytes() == data for name, data in parts.items()
        ):
            raise ValueError('existing House 3 copy differs; left untouched')
        return
    with tempfile.TemporaryDirectory(prefix='.house3-', dir=parent) as tmp:
        tmp = Path(tmp)
        stage = tmp / 'cache'
        stage.mkdir(mode=0o700)
        for name, data in parts.items():
            f = stage / name
            f.write_bytes(data)
            f.chmod(0o400)
        stage.rename(dest)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('house3', type=Path, help='pinned Jacob-House3-RAM.zip')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check-base', action='store_true', help='verify the public ZIP, write nothing')
    group.add_argument('--player', type=Path, help='existing, exact pcm-output-armhf from a verified copy')
    args = parser.parse_args()
    installer, parts = read_base(args.house3)
    print('HOUSE3_ARCHIVE_OK')
    if args.check_base:
        return
    parts['pcm-output-armhf'] = verified(args.player.read_bytes(), PINS['pcm-output-armhf'], 'player')
    parts['SHA256SUMS'] = verified(manifest(parts), RELEASE, 'House 3 manifest')
    parts['install.py'] = installer
    parts['PHONE.sha256'] = manifest(parts)
    publish(parts)
    print('HOUSE3_PHONE_CACHE_OK')

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, KeyError) as exc:
        raise SystemExit(f'STOP: {exc}') from None
