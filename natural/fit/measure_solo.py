"""Measure two Solo deltas relative to the installed Switch2 payload, offline.

Run python -m natural.fit.measure_solo with bsdiff4 1.2.6. Does not connect
to a speaker, emit patches, select a release or estimate free device space.
"""
import gzip
import json
from pathlib import Path
import zipfile

from .build import sha, unpack
from .delta import decode, encode


def release(name, meta):
    root = Path(__file__).resolve().parents[1]
    path = root / 'termux' / ('Jacob-' + name + '.zip')
    info = json.loads((root / (meta + '-release.json')).read_bytes())
    if sha(path.read_bytes()) != info['termux_zip_sha256']:
        raise ValueError(name + ' ZIP')
    with zipfile.ZipFile(path) as archive:
        files, pins, sums = unpack(archive.read('__main__.py'))
        if (pins != info['sha256'] or sums != archive.read('DEVICE.sha256')
                or sha(sums) != info['release']):
            raise ValueError(name + ' inventory')
    return files, info


def measure():
    old, src = release('Switch2', 'switch2')
    new, dst = release('Solo-RAM', 'solo-ram')
    pause = decode(gzip.decompress(old['voice-agent.gz']), old['agent.diff.gz'])
    switch = decode(pause, old['switch.diff.gz'])
    capture = decode(old['voice-capture'], old['capture.diff.gz'])
    for name in ('pcm-output-armhf', 'guardian.sh'):
        if src['sha256'][name] != dst['sha256'][name]:
            raise ValueError(name + ' cannot be shared')
    result = {}
    for name, previous in [('agent', switch), ('capture', capture)]:
        if sha(previous) != src['runtime_sha256'][name]:
            raise ValueError(name + ' source')
        patch = encode(previous, new[name])
        if sha(decode(previous, patch)) != dst['sha256'][name]:
            raise ValueError(name + ' output')
        result[name] = len(patch)
    return result


if __name__ == '__main__':
    sizes = measure()
    for part, size in sizes.items():
        print(part, size, 'bytes')
    print('Streams alone, before metadata and reserve:', sum(sizes.values()), 'bytes,',
          sum((n + 4095) // 4096 * 4 for n in sizes.values()), 'KiB in 4 KiB blocks')
