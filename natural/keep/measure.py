"""Offline Duo 1 / Switch2 size comparison. Run as python -m natural.keep.measure."""
import gzip
import json
from pathlib import Path
import runpy
import zipfile

from natural.fit.build import sha, unpack
from natural.fit.measure_solo import release
from natural.fit.delta import encode, decode


def duo():
    root = Path(__file__).resolve().parents[1]
    archive = root/'termux/Jacob-Duo1-RAM.zip'
    meta = json.loads((root/'duo1-ram-release.json').read_bytes())
    if sha(archive.read_bytes()) != meta['termux_zip_sha256']:
        raise ValueError('Duo ZIP')
    with zipfile.ZipFile(archive) as z:
        src = z.read('__main__.py')
        sums = z.read('DEVICE.sha256')
    if sha(src) != meta['installer_sha256'] or sha(sums) != meta['release']:
        raise ValueError('Duo source')
    program = runpy.run_path(str(archive))['main'].__globals__
    with zipfile.ZipFile(root/'termux/Jacob-House3-RAM.zip') as z:
        old = unpack(z.read('__main__.py'))[0]['agent']
    agent = decode(old, program['base64'].b64decode(program['PATCH']))
    files = {'agent':agent, 'house.sh':program['SCRIPT'], 'SHA256SUMS':sums}
    for name, data in files.items():
        if sha(data) != dict(meta['sha256'],SHA256SUMS=meta['release'])[name]:
            raise ValueError(name)
    return files, meta


if __name__ == '__main__':
    old, src = release('Switch2', 'switch2')
    new, dst = duo()
    pause = decode(gzip.decompress(old['voice-agent.gz']), old['agent.diff.gz'])
    switch = decode(pause, old['switch.diff.gz'])
    if sha(switch) != src['runtime_sha256']['agent']:
        raise ValueError('Switch2')
    if src['sha256']['pcm-output-armhf'] != dst['sha256']['pcm-output-armhf']:
        raise ValueError('player')
    for base, data in [('Switch2',switch), ('Pause',pause)]:
        diff = encode(data, new['agent'])
        if sha(decode(data,diff)) != dst['sha256']['agent']:
            raise ValueError('patch')
        print(base,len(diff), 'bytes delta')
    print('agent.gz',len(gzip.compress(new['agent'],9,mtime=0)))
    print('PCM reused',dst['file_bytes']['pcm-output-armhf'])
    print('raw bytes',sum(dst['file_bytes'].values()))
