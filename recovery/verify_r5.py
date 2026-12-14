#!/usr/bin/env python3
"""Read only local R5 files. No SSH, network, extraction or execution of the archive."""
import hashlib
import json
from pathlib import Path
import re
import sys

R5_RELEASE = '312b0c2b5aa7455d5058a118c32a9347ac62c954d94d1e946443602223444d14'
R5_INSTALLER = '4b126bc43eff3cee822bc524a8d360864efaaebf2f9c63fab462f6f5f9eeb158'
R5_DEVICE = ('bin/jacob_stream_capture', 'bin/jacob_followup_capture',
             'bin/pcm-output-armhf', 'bin/jacob-auto-connector-arm', 'controller.sh', 'guardian.sh')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(items):
    return ''.join(f'{digest(data)}  {name}\n' for name, data in sorted(items.items())).encode()


def check(value, code):
    if not value:
        raise ValueError(code)


def verify_r5(path):
    match = re.fullmatch('baseline-([0-9a-f]{24})', path.name)
    check(match and not path.is_symlink() and not (path / 'bin').is_symlink(), 'path')
    run = match.group(1)
    names = [*R5_DEVICE, 'SHA256SUMS', 'install.py', 'KIT.sha256', 'result.json', 'MANIFEST.sha256']
    if (path / 'phases.txt').exists():
        names.append('phases.txt')
    check({f.name for f in path.iterdir()} == {n.split('/')[0] for n in names}, 'unexpected_files')
    check({f.name for f in (path / 'bin').iterdir()} ==
          {n.split('/')[1] for n in R5_DEVICE if n.startswith('bin/')}, 'bin_layout')
    files = {}
    for name in names:
        f = path / name
        check(not f.is_symlink() and f.is_file() and f.stat().st_size > 0, 'file')
        files[name] = f.read_bytes()
    full = files.pop('MANIFEST.sha256')
    check(full == manifest(files), 'archive_digest')
    check(digest(files['install.py']) == R5_INSTALLER, 'installer')
    release = manifest({n: files[n] for n in R5_DEVICE})
    check(release == files['SHA256SUMS'] and digest(release) == R5_RELEASE, 'device_digest')
    check(files['KIT.sha256'] == manifest({n: files[n] for n in (*R5_DEVICE, 'SHA256SUMS', 'install.py')}), 'kit')
    result = json.loads(files['result.json'])
    expected = ['release=' + R5_RELEASE, 'run=' + run, 'go=0', 'exit=0', 'restore=confirmed']
    for i in range(1, 4):
        expected.extend(['JACOB_DIALOGUE_SOURCE_RELEASE_ACK', f'JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED={i}'])
    expected.append('JACOB_DIALOGUE_TURNS_COMPLETED=3')
    check(isinstance(result, dict) and result.get('accepted') is True and result.get('run') == run and
          result.get('profile') == 'r5' and result.get('release') == R5_RELEASE and
          result.get('required_turns') == 3 and result.get('receipt') == expected, 'result')
    return {'run': run, 'release': R5_RELEASE, 'files': len(files)+1,
            'bytes': sum(map(len, files.values()))+len(full), 'manifest': digest(full),
            'result': digest(files['result.json'])}


def find_r5(home):
    root = home / 'jacob-working/r5'
    error = 'no_baseline'
    for folder in sorted(root.glob('baseline-*')):
        try:
            return folder, verify_r5(folder)
        except (OSError, ValueError, TypeError) as exc:
            error = str(exc) if type(exc) is ValueError and re.fullmatch('[a-z_]+', str(exc)) else 'read_error'
    raise SystemExit('R5_VERIFY_ERROR=' + error)


def print_r5(info):
    print('R5_ARCHIVE_VERIFIED ' + ' '.join(f'{k}={v}' for k, v in info.items()))


if __name__ == '__main__':
    print_r5(find_r5(Path.home())[1])
