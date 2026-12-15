"""Publish a standalone zipapp with the matching source and licence notices."""
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tomllib
import zipfile

from bundle import HERE, package


def sha(b):
    return hashlib.sha256(b).hexdigest()


def assemble(out):
    root = HERE.parent
    program = package((out/'agent').read_bytes(), (out/'capture').read_bytes()).encode()
    (out/'Jacob-Natural.py').write_bytes(program)
    app = runpy.run_path(str(out/'Jacob-Natural.py'))
    data = base64.b64decode(app['PACKED'])
    assert sha(data) == app['PAYLOAD_SHA']
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as tar:
        files = {f.name: tar.extractfile(f).read() for f in tar}
    assert sha(gzip.decompress(files['agent.gz'])) == files['agent.sha256'].decode().strip()
    pins = {k:sha(v) for k,v in files.items()}
    player = 'pcm-output-armhf'
    pins[player] = next(row.split()[0] for row in (root/'recovery/baselines/r5/SHA256SUMS').read_text().splitlines()
                        if row.endswith('  bin/'+player))
    text = ''.join(f'{v}  {k}\n' for k,v in sorted(pins.items())).encode()
    assert pins == app['PINS'] and sha(text) == app['RELEASE']
    sizes = {k:len(v) for k,v in files.items()}
    sizes.update({player:875164, 'SHA256SUMS':len(text)})
    contents = {'__main__.py':program, 'README.md':(HERE/'README.md').read_bytes(),
                'DEVICE.sha256':text}

    def add(name,path):
        if not path.is_file() or path.is_symlink() or name in contents:
            raise ValueError(name)
        contents[name] = path.read_bytes()

    for path in (HERE/'wake').iterdir():
        if path.suffix in ('.md','.py','.f32','.json'):
            add('source/natural/wake/'+path.name,path)
    for item in ['Cargo.lock','HOME.md','CHECKS.md','check_setup.py','home_setup.py','README.md','build.sh','cue.rs','add_drain.py','bundle.py','capture.rs','go.mod',
                 'go.sum','phone.in','termux_zip.py',*(p.name for p in HERE.glob('*.go')),
                 *('device/'+k for k in files if k.endswith(('.sh','.json')))]:
        add('source/natural/'+item,HERE/item)
    for item in ['natural/termux/Jacob-Recover-Voice.py','tests/test_natural_device.py','tests/test_natural_home.py','tests/test_natural_privacy.py','recovery/baselines/natural-6/receipt.json','recovery/baselines/voice-5/receipt.json','recovery/phone.py.in','recovery/verify_r5.py',
                 'recovery/baselines/r5/receipt.json','recovery/baselines/r5/SHA256SUMS',
                 'followup/materialize-source.sh','followup/UPSTREAM_BLOBS.txt']:
        add('source/'+item,root/item)
    for line in (root/'followup/UPSTREAM_BLOBS.txt').read_text().splitlines():
        gitsha, path = line.split('  ')
        src = out/'source'/path
        if subprocess.check_output(['git','hash-object',str(src)]).decode().strip()!=gitsha:
            raise ValueError(path)
        add('source/natural/upstream/'+path,src)
    goroot, modules = [Path(p) for p in subprocess.check_output(['go','env','GOROOT','GOMODCACHE'],text=True).splitlines()]
    add('licenses/Go.txt',goroot/'LICENSE')
    add('licenses/coder-websocket.txt',modules/'github.com/coder/websocket@v1.8.15/LICENSE.txt')
    for f in ['LICENSE','NOTICE','LICENSES/pion-MIT.txt']:
        add('licenses/go-opus/'+f,modules/'github.com/skrashevich/go-opus@v0.1.1'/f)
    rustroot = Path(subprocess.check_output(['rustc','--print','sysroot'],text=True).strip())
    add('licenses/rust-library.html',rustroot/'share/doc/rust/COPYRIGHT-library.html')
    crates = Path(os.environ.get('CARGO_HOME',Path.home()/'.cargo'))/'registry/src'
    for dep in tomllib.loads((HERE/'Cargo.lock').read_text())['package']:
        folder = dep['name']+'-'+dep['version']
        for f in crates.glob('*/'+folder+'/LICENSE*'):
            if f.is_file():
                add('licenses/'+folder+'/'+f.name,f)
    info = dict(status='candidate', hardware_verified=False, release=app['RELEASE'],
                installer_sha256=sha(program), file_bytes=sizes, payload_bytes=sum(sizes.values()),
                termux_local_dependency='verified Voice-5, Natural-6 or R5 '+player, sha256=pins)
    contents['release.json'] = (json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    contents['SHA256SUMS'] = app['manifest'](contents)
    target = HERE/'termux'/'Jacob-Ready.zip'
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target,'w') as archive:
        for name, body in sorted(contents.items()):
            entry = zipfile.ZipInfo(name)
            entry.external_attr = (0o100755 if name.endswith('.sh') else 0o100644)<<16
            archive.writestr(entry,body,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    with zipfile.ZipFile(target) as archive:
        assert archive.testzip() is None
        assert {k:archive.read(k) for k in archive.namelist()} == contents
    info['termux_zip_sha256'] = sha(target.read_bytes())
    (HERE/'ready-release.json').write_text(json.dumps(info,indent=2,sort_keys=True)+'\n')
    print(info['termux_zip_sha256'],target.name,info['release'],info['payload_bytes'])


if __name__ == '__main__':
    assemble(Path(sys.argv[1]).resolve())
