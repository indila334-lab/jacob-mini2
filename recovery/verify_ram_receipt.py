"""Verify the Switch3/4/5/6, Cue, Hear, Fresh, Talk and Solo RAM phone inventories offline from the four reported digests.

This does not prove a physical switch or create an on-device baseline.
Incomplete runs are never promoted to successful outcomes.
"""
import argparse
import json
import re
import sys
import zipfile

if __package__:
    from .verify_natural_receipt import NATURAL, inventory, sha
else:
    from verify_natural_receipt import NATURAL, inventory, sha


def compare(result, lights, manifest, phone, files, *, observation=False, confirmed=True, version="switch3"):
    if not all(re.fullmatch(r'[0-9a-f]{64}',s) for s in (result,lights,manifest,phone)):
        raise ValueError('invalid_digest')
    if not confirmed and not observation:
        raise ValueError('unconfirmed_restore')
    if version not in ('switch3','switch4','switch5','switch6','cue','hear','fresh','talk','solo'):
        raise ValueError('version')
    info=json.loads((NATURAL/(version+'-ram-release.json')).read_text())
    path=NATURAL/'termux'/('Jacob-'+version.title()+'-RAM.zip')
    if sha(path.read_bytes())!=info['termux_zip_sha256']:
        raise ValueError('zip_hash')
    pins=info['sha256']
    sums=inventory(pins)
    with zipfile.ZipFile(path) as archive:
        if archive.read('DEVICE.sha256')!=sums or sha(sums)!=info['release']:
            raise ValueError('kit_inventory')
        installer=sha(archive.read('__main__.py'))
        if installer!=info['installer_sha256']:
            raise ValueError('installer')
    stock=b'STOCK_RESTORE=confirmed\n' if confirmed else b'STOCK_RESTORE=unconfirmed\n'
    name='observation.json' if observation else 'outcome.json'
    saved={**pins,'SHA256SUMS':sha(sums),name:result,
           'verification':sha(stock),'light-results.json':lights}
    run=inventory(saved)
    if sha(run)!=manifest:
        raise ValueError('result_inventory')
    archived={**saved,'MANIFEST.sha256':manifest,'install.py':installer}
    local=inventory(archived)
    if sha(local)!=phone or files!=len(archived)+1:
        raise ValueError('phone_manifest_or_count')
    return {'SHA256SUMS':sums,'MANIFEST.sha256':run,'PHONE.sha256':local}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('result','lights','manifest','phone'):
        parser.add_argument('--'+key,required=True)
    parser.add_argument('--version',choices=('switch3','switch4','switch5','switch6','cue','hear','fresh','talk','solo'),default='switch3')
    parser.add_argument('--files',type=int,required=True)
    parser.add_argument('--observation',action='store_true')
    parser.add_argument('--unconfirmed',dest='confirmed',action='store_false')
    args=parser.parse_args()
    try:
        matched=compare(**vars(args))
    except (ValueError,KeyError,OSError,zipfile.BadZipFile) as exc:
        sys.exit('Receipt mismatch: '+str(exc))
    kind='observation' if args.observation else 'trial'
    print(f'RAM_INVENTORIES_MATCH kind={kind} files={args.files} release='+sha(matched['SHA256SUMS']))


if __name__=='__main__':
    main()
