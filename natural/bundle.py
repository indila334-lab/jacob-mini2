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


def package(agent, capture, *, fixture=False, fit=None, pause=False):
    if pause and fit is None:
        raise ValueError('Pause requires the compact layout')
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
    voice = json.loads((RECOVERY / "baselines/voice-5/receipt.json").read_text())
    prior = json.loads((RECOVERY / "baselines/pause-4/receipt.json").read_text())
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
    payload['agent.sha256'] = hashlib.sha256(agent).hexdigest().encode()+b'\n'
    if fit is None:
        payload['agent.gz'] = gzip.compress(agent, compresslevel=9, mtime=0)
        payload['capture'] = capture
    else:
        expected={'voice-agent.gz','voice-capture','agent.diff.gz','capture.diff.gz','compose'}
        if pause:
            expected.add('switch.diff.gz')
        if set(fit) != expected:
            raise ValueError('fit components')
        payload.update(fit)
        payload['capture.sha256'] = hashlib.sha256(capture).hexdigest().encode()+b'\n'
        payload['expand.sh'] = (HERE/'fit'/'expand.sh').read_bytes()
        subprocess.run(['sh','-n'], input=payload['expand.sh'], check=True)
        params = json.loads(payload['params.json'])
        params.update(profile='mini2-jacob-ready-fit', storage='JFI1 stream from immutable Voice-5 files')
        if pause:
            params.pop('fallback_only_without_classified_speech_ms')
            params['boundary_shape_hint'] = params.pop('speech_shape')
            params.update(profile='mini2-jacob-switch',derived_from=prior['release'],
                          storage='JFI1 stream from immutable Pause-4 files',
                          polite_light_requests=True,optional_finish_courtesy=True,
                          numbered_light_results=True,
                          wake_extra_offsets_ms=[20,40], wake_extra_min_logit_exclusive=4.0,
                          wake_extra_candidate_logit_exclusive=0, wake_extra_candidate_steps=3,
                          speech_activity=dict(model='Silero VAD 6.3 16k op15 q16',
                            sha256=hashlib.sha256((HERE/'vad/silero.q16').read_bytes()).hexdigest(),
                            window_samples=512,context_samples=64,peak_decay=.98,peak_target=.25,
                            start=.5,keep=.35,weak_packets=2,pre_roll_ms=600,
                            modifies_pcm=False,short_fallback='isolated onset then exact digital silence',
                            manual_end='centre button'),
                          home_response='exact group or pinned devices, one POST, per-device DONE and readback')
        payload['params.json'] = (json.dumps(params, indent=2, ensure_ascii=False)+'\n').encode()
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
    for name,value in [('RELEASE',release),('PINNED',receipt),('SIX',six),('VOICE_RUN',voice['run']),('VOICE_RELEASE',voice['release']),('PINS',pins),
                       ('PAUSE_RUN',prior['run']),('PAUSE_RELEASE',prior['release']),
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
