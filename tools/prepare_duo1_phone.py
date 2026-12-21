#!/usr/bin/env python3
"""Prepare Duo1 on the phone. Never contacts the speaker or executes downloaded files."""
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
    return unpack(raw)


def unpack(raw):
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

# All network reads point at immutable public Git commits. Never send local files.
REPO = 'https://raw.githubusercontent.com/indila334-lab/jacob-mini2/'
BASE = ('75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/termux/Jacob-House3-RAM.zip', ARCHIVE)
PLAYER = ('7263572fb73c726a543a79ada64a4c512a6c2ae2/duo1/pcm-output-armhf', PINS['pcm-output-armhf'])
DUO = ('fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/termux/Jacob-Duo1-RAM.zip',
       'b690bd9bd5e954fcbcd60af42d98ff54e24fd27bd2821f599e7a3ab2dab489bd')
KEEP = ('755c3196b30a90c6a31f067b85a7a1e1ced46036/natural/termux/Jacob-Keep1b.zip',
        'a0f0f33ccd5e6f8c7062d25bfe283b2cf2d4f3355d5e272b3abbc057e5f3cca5')
BOOT = ('d40bcb5b9def70c66a751ceef9fd5f6879b79ba2/natural/termux/Jacob-DuoBoot.zip',
        'c3dd049317790c56a6be166c4ba064161df7bcfd8b768693c2995436e10152ca')


def fetch(component, save=False):
    from urllib.request import urlopen
    rel, pin = component
    dest = Path.home() / Path(rel).name
    if save and (dest.exists() or dest.is_symlink()):
        if dest.is_symlink() or not dest.is_file():
            raise ValueError(f'unsafe destination: {dest.name}')
        return verified(dest.read_bytes(), pin, dest.name)
    with urlopen(REPO + rel, timeout=90) as response:
        data = verified(response.read(12 * 1024 * 1024), pin, dest.name)
    if save:
        with dest.open('xb') as f:
            f.write(data)
        verified(dest.read_bytes(), pin, dest.name)
    return data


def configure():
    # Offline only. Reject the getpass fallback that would echo input.
    import getpass
    import json
    from urllib.parse import urlsplit
    import warnings
    first = Path.home() / 'xiaozhi_test.json'
    second = Path.home() / 'xiaozhi_response.json'
    if any(p.exists() or p.is_symlink() for p in (first, second)):
        raise ValueError('existing XiaoZhi file, left unchanged')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            mac, uuid, url, token = (getpass.getpass(label + ' (hidden): ').strip()
                                     for label in ('MAC', 'UUID', 'WebSocket URL', 'Token'))
        except (getpass.GetPassWarning, EOFError):
            raise ValueError('private interactive terminal required') from None
    try:
        addr = urlsplit(url)
        ok = (addr.scheme == 'wss' and addr.hostname and addr.username is None
              and addr.password is None and not any(c.isspace() for c in url))
    except ValueError:
        ok = False
    values = dict(mac=mac, uuid=uuid, url=url, token=token)
    if (not ok or len(json.dumps(values).encode()) > 8192
            or any(not v or '<' in v or '>' in v for v in values.values())):
        raise ValueError('invalid XiaoZhi settings')
    for p, obj in ((first, dict(mac=mac, uuid=uuid)),
                   (second, dict(websocket=dict(url=url, token=token)))):
        with p.open('x') as out:
            os.fchmod(out.fileno(), 0o600)
            json.dump(obj, out)
    print('LOCAL_CONFIG_CREATED')


def address():
    """Only for the optional original Keep1b and DuoBoot utilities."""
    import ipaddress
    path = Path.home() / 'jacob-r4diag' / 'r4diag-phone.sh'
    if path.parent.is_symlink() or path.is_symlink() or path.exists():
        raise ValueError('existing address file or symlink, left unchanged')
    try:
        addr = ipaddress.IPv4Address(input('Mini 2 LAN IPv4: ').strip())
        if not any(addr in ipaddress.ip_network(n) for n in
                   ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
            raise ValueError
    except (ValueError, EOFError):
        raise ValueError('private LAN IPv4 required') from None
    path.parent.mkdir(mode=0o700, exist_ok=True)
    with path.open('x') as out:
        os.fchmod(out.fileno(), 0o600)
        # Only a comment. The pinned utilities parse this pattern as data.
        out.write(f'# Duo1 address only -p 2222 root@{addr}\n')
    print('LOCAL_ADDRESS_SAVED')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('house3', nargs='?', type=Path, help='offline House 3 ZIP')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--check-base', action='store_true')
    group.add_argument('--player', type=Path, help='exact local pcm-output-armhf')
    group.add_argument('--download', action='store_true', help='prepare public Duo1 files')
    group.add_argument('--configure', action='store_true', help='create local XiaoZhi files offline')
    group.add_argument('--address', action='store_true', help='save local address for optional Keep utilities')
    group.add_argument('--keep-tools', action='store_true', help='download optional tools only')
    args = parser.parse_args()
    if bool(args.house3) != bool(args.check_base or args.player):
        parser.error('provide the House 3 ZIP only with --check-base or --player')
    if args.configure:
        return configure()
    if args.address:
        return address()
    if args.keep_tools:
        fetch(KEEP, save=True)
        fetch(BOOT, save=True)
        print('KEEP_TOOLS_VERIFIED')
        return
    if args.download:
        installer, parts = unpack(fetch(BASE))
        player = fetch(PLAYER)
        fetch(DUO, save=True)
    else:
        installer, parts = read_base(args.house3)
        player = None if args.check_base else args.player.read_bytes()
    print('HOUSE3_ARCHIVE_OK')
    if args.check_base:
        return
    parts['pcm-output-armhf'] = verified(player, PINS['pcm-output-armhf'], 'player')
    parts['SHA256SUMS'] = verified(manifest(parts), RELEASE, 'House 3 manifest')
    parts['install.py'] = installer
    parts['PHONE.sha256'] = manifest(parts)
    publish(parts)
    print('HOUSE3_PHONE_CACHE_OK')
    if args.download:
        print('DUO1_ZIP_OK')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, KeyError) as exc:
        raise SystemExit(f'STOP: {exc}') from None
