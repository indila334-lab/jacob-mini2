"""Build an isolated Hear trial using the released Cue capture and phone timer."""
import argparse
import io
import json
from pathlib import Path
import zipfile

from build import (NATURAL, HERE, build_agent, make_program, manifest, original,
                   publish, replace_once, sha, unpack)

CUE = '5adcaae9a331c65fb516d5caa8c27b9e0412a75f8cc850e96765ef7654dd2cd1'


def build(out):
    base = (NATURAL/'termux/Jacob-Cue-RAM.zip').read_bytes()
    if sha(base) != CUE:
        raise ValueError('Cue pin')
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        items = {name:z.read(name) for name in z.namelist()}
    if items.pop('SHA256SUMS') != manifest(items):
        raise ValueError('source inventory')
    files, pins, sums = unpack(items['__main__.py'])
    if sums != items['DEVICE.sha256']:
        raise ValueError('source kit')
    out.mkdir(parents=True, exist_ok=True)
    files['agent'] = build_agent(NATURAL, out/'agent')
    program, sums, pins = make_program(original()[0]['__main__.py'], files, pins['pcm-output-armhf'])
    entry = (HERE/'hear.in').read_text() + '\n' + (HERE/'cue_entry.in').read_text()
    program = replace_once(program.decode(), "if __name__=='__main__':\n    try:\n        main()",
                           entry.rstrip())
    program = replace_once(program, 'Имя пока не распознано. Можно один раз коснуться средней кнопки.',
                           'Жду имя. Если удобнее, коснитесь средней кнопки один раз.')
    program = replace_once(program, '    seen=display.summary()',
                           '    seen=display.summary() if display.lights else {}')
    compile(program, 'hear-trial', 'exec')
    items['__main__.py'] = program.encode()
    items['DEVICE.sha256'] = sums
    for path in [*NATURAL.glob('*.go'), HERE/'build_hear.py', HERE/'hear.in']:
        items['source/natural/'+str(path.relative_to(NATURAL))] = path.read_bytes()
    info = json.loads(items['release.json'])
    sizes = info['file_bytes']
    sizes['agent'] = len(files['agent'])
    info.update(source_zip_sha256=CUE, sha256=pins, release=sha(sums),
                installer_sha256=sha(items['__main__.py']), payload_bytes=sum(sizes.values()))
    items['release.json'] = (json.dumps(info,indent=2,sort_keys=True)+'\n').encode()
    publish(out, 'Hear', items, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    build(parser.parse_args().out)
