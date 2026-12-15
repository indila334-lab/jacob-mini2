"""Reproducibly package the owner-only natural dialogue trial as a single file."""
import argparse
import ast
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
RECOVERY = HERE.parent / 'recovery'


def package(agent, capture, *, fixture=False):
    fromfile = (RECOVERY / 'phone.py.in').read_text()
    # Reuse the exact validated Termux SSH/config helpers. Neither the old
    # controller nor its payload or opt-in modes belong on the new device.
    selected = ['require', 'regular', 'config', 'connection', 'remote', 'stream']
    source = '\n\n'.join(re.search(r'^def '+name+r'\(.*?(?=\n\ndef )', fromfile, re.M | re.S)[0]
                         for name in selected)
    ast.parse(source)
    verifier = (RECOVERY / 'verify_r5.py').read_text().split("if __name__ == '__main__':")[0]
    receipt = json.loads((RECOVERY / 'baselines/r5/receipt.json').read_text())
    six = json.loads((RECOVERY / "baselines/natural-6/receipt.json").read_text())
    voice_run = json.loads((RECOVERY / "baselines/voice-5/receipt.json").read_text())["run"]
    names = ('archive.sh','common.sh','controller.sh','guardian.sh','manager.sh','params.json')
    payload = {name:(HERE/'device'/name).read_bytes() for name in names}
    for name in payload:
        if name.endswith('.sh'):
            subprocess.run(['sh','-n'], input=payload[name], check=True)
    if not fixture:
        for binary in (agent, capture):
            if binary[:6] != b'\x7fELF\x01\x01' or binary[18:20]!=b'\x28\x00' or binary[39]!=5:
                raise ValueError('not an ARM EABI5 ELF')
        if not capture[37]&4 or b'/lib/ld-linux-armhf.so.3' not in capture:
            raise ValueError('capture ABI')
        glibc = [tuple(map(int,v.split(b'.'))) for v in re.findall(rb'GLIBC_(\d+(?:\.\d+)+)',capture)]
        if not glibc or max(glibc)>(2,23):
            raise ValueError('capture glibc')
    payload['agent.gz'] = gzip.compress(agent, compresslevel=9, mtime=0)
    payload['agent.sha256'] = hashlib.sha256(agent).hexdigest().encode()+b'\n'
    payload['capture'] = capture
    pins = {k:hashlib.sha256(v).hexdigest() for k,v in payload.items()}
    pins['pcm-output-armhf']='0948f9ffda5ca75d44a4d9a4ce410abdbe6f68653a20dab750f38da12a30267c'
    release = hashlib.sha256(''.join(f'{v}  {k}\n' for k,v in sorted(pins.items())).encode()).hexdigest()
    data=io.BytesIO()
    with tarfile.open(fileobj=data,mode='w',format=tarfile.USTAR_FORMAT) as tar:
        for k,b in sorted(payload.items()):
            t=tarfile.TarInfo(k)
            t.mode=0o500
            t.size=len(b)
            tar.addfile(t,io.BytesIO(b))
    packed=gzip.compress(data.getvalue(),compresslevel=9,mtime=0)
    generated = (HERE / 'phone.in').read_text().replace('# VERIFY_R5',verifier).replace('# TERMUX',source)
    generated=generated.replace('# HOME_SETUP',(HERE/'home_setup.py').read_text())
    generated=generated.replace('# CHECK_SETUP',(HERE/'check_setup.py').read_text())
    for name,value in [('RELEASE',release),('PINNED',receipt),('SIX',six),('VOICE_RUN',voice_run),('PINS',pins),
                       ('PAYLOAD_SHA',hashlib.sha256(packed).hexdigest())]:
        generated=generated.replace('@'+name+'@',repr(value))
    generated=generated.replace('@PACKED@',base64.encodebytes(packed).decode())
    compile(generated,'Jacob-Natural.py','exec')
    return generated


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for arg in ['agent','capture','output']:
        parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    rendered=package(args.agent.read_bytes(),args.capture.read_bytes())
    args.output.write_text(rendered)
    print(hashlib.sha256(args.output.read_bytes()).hexdigest(),args.output.name)
