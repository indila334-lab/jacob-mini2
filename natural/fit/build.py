"""Build Jacob Switch in a separate directory, preserving previously issued ZIPs."""
import argparse
import ast
import base64
import gzip
import hashlib
from importlib.metadata import distribution
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from bundle import package
from fit.delta import decode, encode

ORIGINAL = {
    'Pause':'b196aeadbd6400156752271a9b9d3c1224924588936389d94f2af0ad4393faac',
    'Voice':'b551fd03ae5fe4766cedd44ab3b529f3795d285d929e87a66e12a26f1da32e35',
    'Ready':'1f9e1e46a461fedb40d78c550a2a1f0f6780b09f1437b727d22925b77172cdb8',
}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(items):
    return ''.join(f'{sha(data)}  {name}\n' for name,data in sorted(items.items())).encode()


def unpack(program):
    # Read only literal build constants. Never execute an imported installer.
    needed = {'PACKED','PAYLOAD_SHA','RELEASE','PINS'}
    constants = {node.targets[0].id:ast.literal_eval(node.value) for node in ast.parse(program).body
                 if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                 and node.targets[0].id in needed}
    packed = base64.b64decode(constants['PACKED'])
    if sha(packed) != constants['PAYLOAD_SHA']:
        raise ValueError('payload')
    with tarfile.open(fileobj=io.BytesIO(packed),mode='r:gz') as archive:
        files = {f.name:archive.extractfile(f).read() for f in archive if f.isfile()}
    pins = constants['PINS']
    inventory = ''.join(f'{v}  {n}\n' for n,v in sorted(pins.items())).encode()
    if sha(inventory) != constants['RELEASE'] or {k:sha(v) for k,v in files.items()} != {
            k:v for k,v in pins.items() if k != 'pcm-output-armhf'}:
        raise ValueError('pinned device inventory')
    return files, pins, inventory


def original(name):
    raw = (HERE/'termux'/('Jacob-'+name+'.zip')).read_bytes()
    if sha(raw) != ORIGINAL[name]:
        raise ValueError('wrong original '+name)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        contents = {k:z.read(k) for k in z.namelist()}
    if contents.pop('SHA256SUMS') != manifest(contents):
        raise ValueError('source inventory')
    files, pins, inventory = unpack(contents['__main__.py'])
    agent=(decode(gzip.decompress(files['voice-agent.gz']),files['agent.diff.gz'])
           if name=='Pause' else gzip.decompress(files['agent.gz']))
    if contents['DEVICE.sha256'] != inventory or files['agent.sha256'].strip().decode() != sha(agent):
        raise ValueError('original components')
    return files, contents


def build_agent(src, dest):
    env = dict(os.environ, CGO_ENABLED='0', GOOS='linux', GOARCH='arm', GOARM='7',
               GOWORK='off', GOFLAGS='')
    if subprocess.check_output(['go','env','GOVERSION'],cwd=src,env=env,text=True).strip() != 'go1.27.5':
        raise ValueError('Go version')
    subprocess.run(['go','build','-mod=readonly','-trimpath','-buildvcs=false',
                    '-ldflags=-s -w -buildid=', '-o',dest,'.'], cwd=src, env=env,check=True)
    return dest.read_bytes()


def build(out):
    out.mkdir(parents=True,exist_ok=True)
    if out.resolve()==(HERE/'termux').resolve():
        raise ValueError('use a separate staging directory')
    old, contents = original('Pause')
    baseline = json.loads((HERE.parent/'recovery/baselines/pause-4/receipt.json').read_text())
    if sha(contents['DEVICE.sha256'])!=baseline['release'] or baseline['termux_zip_sha256']!=ORIGINAL['Pause']:
        raise ValueError('Pause baseline')
    prior = decode(gzip.decompress(old['voice-agent.gz']),old['agent.diff.gz'])
    agent = build_agent(HERE,out/'agent')
    capture = decode(old['voice-capture'],old['capture.diff.gz'])
    if sha(capture)!=old['capture.sha256'].strip().decode():
        raise ValueError('capture')
    if subprocess.check_output(['zig','version'],text=True).strip() != '0.14.1':
        raise ValueError('zig version')
    subprocess.run(['zig','cc','-target','arm-linux-musleabihf','-mcpu=cortex_a7','-Os','-static',
                    '-s','-Wall','-Wextra','-Werror',HERE/'fit/compose.c','-o',out/'compose'],check=True)
    fit = {k:old[k] for k in ('voice-agent.gz','voice-capture','agent.diff.gz','capture.diff.gz')}
    fit['compose'] = (out/'compose').read_bytes()
    fit['switch.diff.gz'] = encode(prior,agent)
    program = package(agent, capture, fit=fit, pause=True).encode()
    files, pins, inventory = unpack(program)
    if pins['pcm-output-armhf'] != json.loads(contents['release.json'])['sha256']['pcm-output-armhf']:
        raise ValueError('player')
    sizes = {k:len(v) for k,v in files.items()}
    sizes.update({'pcm-output-armhf':875164,'SHA256SUMS':len(inventory)})
    shared = ['voice-agent.gz','voice-capture','pcm-output-armhf','agent.diff.gz']
    required = 24+sum((size+4095)//4096*4 for name,size in sizes.items() if name not in shared)
    info = dict(status='candidate', hardware_verified=False, release=sha(inventory),
                installer_sha256=sha(program), file_bytes=sizes, payload_bytes=sum(sizes.values()),
                termux_local_dependency='verified Pause-4, Voice-5, Natural-6 or R5 pcm-output-armhf',
                sha256=pins, shared_files=shared, required_kib_with_shared_files=required,
                runtime_sha256=dict(agent=sha(agent),capture=sha(capture)),
                original_zip_sha256=ORIGINAL)
    contents['release.json'] = (json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    contents['__main__.py'] = program
    contents['DEVICE.sha256'] = inventory
    contents['README.md'] = (HERE/'README.md').read_bytes()
    # Retain exact Pause source and licences, update edited scripts and add the
    # storage sources. No phone data and no environment-dependent directory scan.
    for name in ('README.md','HOME.md','phone.in','bundle.py','device/common.sh','device/controller.sh',
                 'fit/build.py','fit/compose.c','fit/expand.sh','fit/delta.py','fit/README.md'):
        contents['source/natural/'+name] = (HERE/name).read_bytes()
    contents['source/tests/test_ready_fit.py'] = (HERE.parent/'tests/test_ready_fit.py').read_bytes()
    # Explicit public source inventory. Lab samples, credentials and logs stay out.
    for name in ('switch.go','switch_test.go','mixed_light_test.go','pause_test.go','vad.go','vad_test.go','ambient_test.go',
                 'vad/silero.q16','vad/LICENSE','vad/pack.py','vad/lab.py','vad/README.md'):
        contents['source/natural/'+name] = (HERE/name).read_bytes()
    for key in list(contents):
        if key.startswith('source/natural/') and key.endswith('.go'):
            contents[key] = (HERE.parent/key.removeprefix('source/')).read_bytes()
    contents['source/recovery/verify_natural_receipt.py'] = (HERE.parent/'recovery/verify_natural_receipt.py').read_bytes()
    contents['source/recovery/baselines/pause-4/receipt.json'] = (HERE.parent/'recovery/baselines/pause-4/receipt.json').read_bytes()
    contents['source/tests/test_natural_privacy.py'] = (HERE.parent/'tests/test_natural_privacy.py').read_bytes()
    contents['licenses/silero-vad.txt'] = (HERE/'vad/LICENSE').read_bytes()
    ziglib = Path(json.loads(subprocess.check_output(['zig','env']))['lib_dir'])
    contents['licenses/musl.txt'] = (ziglib/'libc/musl/COPYRIGHT').read_bytes()
    contents['licenses/zig.txt'] = (ziglib.parent/'LICENSE').read_bytes()
    contents['licenses/bsdiff4.txt'] = distribution('bsdiff4').read_text('LICENSE').encode()
    contents['SHA256SUMS'] = manifest(contents)
    target = out/'Jacob-Switch2.zip'
    with zipfile.ZipFile(target,'w') as archive:
        for name, body in sorted(contents.items()):
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (0o100755 if name.endswith('.sh') else 0o100644)<<16
            archive.writestr(entry,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None or {k:archive.read(k) for k in archive.namelist()} != contents:
            raise ValueError('published inventory')
    info['termux_zip_sha256'] = sha(target.read_bytes())
    (out/(target.stem.removeprefix('Jacob-').lower()+'-release.json')).write_text(json.dumps(info,indent=2,sort_keys=True)+'\n')
    print(target.name,info['termux_zip_sha256'],info['release'],required,'KiB')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path)
    args=parser.parse_args()
    build(args.out.resolve())
