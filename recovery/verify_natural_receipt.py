#!/usr/bin/env python3
"""Compare the two owner's digests with the pinned release. No device, logs or secrets.

A match establishes inventory consistency, not a physical trial or successful
actions. It cannot replace the owner's report or readback on the two devices.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

NATURAL = Path(__file__).resolve().parents[1]/'natural'
PROFILES = ('voice','ready','fit','light','pause','switch','switch2','switch3')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(hashes):
    return ''.join(f'{value}  {name}\n' for name,value in sorted(hashes.items())).encode()


def compare(profile, result, manifest, phone, files):
    if profile not in PROFILES:
        raise ValueError('unknown_release')
    if not all(re.fullmatch(r'[0-9a-f]{64}',s) for s in (result,manifest,phone)):
        raise ValueError('invalid_digest')
    info=json.loads((NATURAL/(profile+'-release.json')).read_text())
    path=NATURAL/'termux'/('Jacob-'+profile.title()+'.zip')
    if sha(path.read_bytes()) != info['termux_zip_sha256']:
        raise ValueError('zip_hash')
    base=info['sha256']
    sums=inventory(base)
    with zipfile.ZipFile(path) as z:
        if z.read('DEVICE.sha256') != sums or sha(sums) != info['release']:
            raise ValueError('device_inventory')
        installer=sha(z.read('__main__.py'))
        if installer != info['installer_sha256']:
            raise ValueError('installer')
    saved={**base,'SHA256SUMS':sha(sums),'outcome.json':result,
           'verification':sha(b'mode=trial go=0 stock=confirmed\n')}
    device_inventory=inventory(saved)
    if sha(device_inventory) != manifest:
        raise ValueError('snapshot_manifest')
    local={**saved,'MANIFEST.sha256':manifest,'install.py':installer}
    phone_inventory=inventory(local)
    if sha(phone_inventory) != phone or files != len(local)+1:
        raise ValueError('phone_manifest_or_count')
    return {'SHA256SUMS':sums,'MANIFEST.sha256':device_inventory,'PHONE.sha256':phone_inventory}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',choices=PROFILES)
    for name in ('result','manifest','phone'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--files',type=int,required=True)
    args=parser.parse_args()
    try:
        matched=compare(**vars(args))
    except (ValueError,KeyError,OSError,zipfile.BadZipFile) as exc:
        sys.exit('Receipt mismatch: '+str(exc))
    print('INVENTORIES_MATCH release='+sha(matched['SHA256SUMS'])+' files='+str(args.files))


if __name__ == '__main__':
    main()
