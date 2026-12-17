"""Build the isolated Cue trial from the released Switch6 and a fresh ARM capture.

Run natural/build.sh OUT first, then python3 natural/ram/build_cue.py OUT.
The released agent, player, recovery scripts and light controls are reused.
"""
import argparse
import io
import json
from pathlib import Path
import zipfile

from build import NATURAL, make_program, manifest, original, publish, replace_once, sha, unpack

BASE = 'c1d08fac01b5186b096218439b1b601c2f4b8c5f50f1a5732b503472b2736a8a'
CAPTURE = '09588dd60c2d05422eab3422efe926679c282523a654e89c7ca258fa9da5fc1d'
WAIT01 = 'e92fb58617466f0a0d9279124c1000adae719cb199c5e6baf98da2f339afa183'


def build(out):
    base = (NATURAL/'termux/Jacob-Switch6-RAM.zip').read_bytes()
    capture = (out/'capture').read_bytes()
    timer = (NATURAL/'termux/Jacob-Wait.py').read_bytes()
    if (sha(base), sha(capture), sha(timer)) != (BASE, CAPTURE, WAIT01):
        raise ValueError('unexpected Switch6, ARM capture or timer')
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        items = {name:z.read(name) for name in z.namelist()}
    if items.pop('SHA256SUMS') != manifest(items):
        raise ValueError('source inventory')
    files, pins, sums = unpack(items['__main__.py'])
    if sums != items['DEVICE.sha256']:
        raise ValueError('source kit')
    source = original()[0]['__main__.py']
    player = pins['pcm-output-armhf']
    if make_program(source, files, player)[0] != items['__main__.py']:
        raise ValueError('phone template drift')
    files['capture'] = capture
    program, sums, pins = make_program(source, files, player)
    entry = (NATURAL/'ram/cue_entry.in').read_text()
    program = replace_once(program.decode(), "if __name__=='__main__':\n    try:\n        main()",
                           entry.rstrip()).encode()
    compile(program, 'cue-trial', 'exec')
    # Specialize the tested phone timer. Keep the published WAIT01 intact.
    timer = replace_once(timer.decode(), 'WAIT = 30\n', 'WAIT = 10\n')
    items['wait_phone.py'] = timer.replace('WAIT01', 'WAIT02').encode()
    items['__main__.py'] = program
    items['DEVICE.sha256'] = sums
    for name in ('cue.rs', 'cue_reference_test.go', 'cue_test.go', 'ram/build.py',
                 'ram/build_cue.py', 'ram/cue_entry.in', 'termux/Jacob-Wait.py'):
        items['source/natural/'+name] = (NATURAL/name).read_bytes()
    info = json.loads(items['release.json'])
    sizes = info['file_bytes']
    sizes['capture'] = len(capture)
    info.update(source_zip_sha256=BASE, sha256=pins, release=sha(sums),
                installer_sha256=sha(program), payload_bytes=sum(sizes.values()),
                first_cue_gain=3, trial_wait_seconds=10)
    items['release.json'] = (json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    publish(out, 'Cue', items, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    build(parser.parse_args().out)
