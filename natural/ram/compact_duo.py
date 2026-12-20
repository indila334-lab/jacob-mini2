"""Publish a small Duo kit against the verified House 3 phone copy."""
from base64 import b64encode
import json
from pathlib import Path
import zipfile

from build import NATURAL, manifest, sha, replace_once
from natural.fit.build import unpack
from natural.fit.delta import encode, decode


def compact(out):
    archive = NATURAL/'termux/Jacob-House3-RAM.zip'
    base = json.loads((NATURAL/'house3-ram-release.json').read_bytes())
    if sha(archive.read_bytes()) != base['termux_zip_sha256']:
        raise ValueError('House 3 archive')
    with zipfile.ZipFile(archive) as z:
        old = unpack(z.read('__main__.py'))[0]['agent']
    with zipfile.ZipFile(out/'Jacob-Duo-RAM.zip') as z:
        src = z.read('__main__.py')
        files, pins, sums = unpack(src)
        info = json.loads(z.read('release.json'))
    patch = encode(old, files['agent'])
    if sha(decode(old, patch)) != pins['agent'] or base['sha256']['pcm-output-armhf']!=pins['pcm-output-armhf']:
        raise ValueError('incompatible kit')
    # A precise patch is unpacked in memory on the phone only. Save the
    # reconstructed full payload under its own inventory before any staging.
    text = src.decode()
    text = text[:text.index('PAYLOAD_SHA =')] + f"""
PATCH = {b64encode(patch)!r}
HOUSE_RELEASE = {base['release']!r}
HOUSE_INSTALLER = {base['installer_sha256']!r}
HOUSE_AGENT = {sha(old)!r}
SCRIPT = {files['house.sh']!r}
import struct

""" + 'def decode(' + (NATURAL/'fit/delta.py').read_text().split('def decode(',1)[1] + '\n\n' + text[text.index('def root():'):]
    first=text.index('    blob=base64.b64decode(PACKED)')
    text=text[:first]+"""    folder=root()/'kits'/HOUSE_RELEASE/HOUSE_INSTALLER
    original=folder/'agent'
    require(regular(original) and digest(original.read_bytes())==HOUSE_AGENT,
            'Не найдена проверенная копия House 3 на телефоне. Запуска не было.')
    files={'agent':decode(original.read_bytes(),base64.b64decode(PATCH)),
           'house.sh':SCRIPT,'pcm-output-armhf':(folder/'pcm-output-armhf').read_bytes()}
"""+text[text.index('    check({n:digest(b) for n,b in files.items()}',first):]
    text=replace_once(text,"    ssh=connection(None)","""    if args.prepare:
        config()
        prepare(files_for_trial())
        return
    ssh=connection(None)""")
    text=replace_once(text,"('trial','status','stop','resume')","('trial','status','stop','resume','prepare')")
    compile(text,'duo','exec')
    info.update(installer_sha256=sha(text.encode()),base_release=base['release'],delta_bytes=len(patch))
    items={'__main__.py':text.encode(),'DEVICE.sha256':sums,
           'release.json':(json.dumps(info,indent=2,sort_keys=True)+'\n').encode()}
    with zipfile.ZipFile(out/'Jacob-Duo-RAM.zip') as z:
        for name in z.namelist():
            if name.startswith('licenses/'):
                items[name]=z.read(name)
    from build import publish
    publish(out,'Duo1',items,info)


if __name__=='__main__':
    import sys
    compact(Path(sys.argv[1]))
