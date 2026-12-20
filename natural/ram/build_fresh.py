"""Fresh RAM trial. Keep Hear's capture, stock restoration and WAIT02 phone handoff."""
import argparse
import io
import json
from pathlib import Path
import zipfile

from build import (NATURAL, HERE, build_agent, make_program, manifest, original,
                   publish, replace_once, sha, unpack)

HEAR = '959d62bf9de459efbc90391a547617f8e253259ae8c76c3501ba7e234e1e683a'


def build(out):
    base = (NATURAL/'termux/Jacob-Hear-RAM.zip').read_bytes()
    if sha(base) != HEAR:
        raise ValueError('Hear pin')
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        items = {name: z.read(name) for name in z.namelist()}
    if items.pop('SHA256SUMS') != manifest(items):
        raise ValueError('source inventory')
    files, prior, sums = unpack(items['__main__.py'])
    if sums != items['DEVICE.sha256']:
        raise ValueError('source kit')
    out.mkdir(parents=True, exist_ok=True)
    files['agent'] = build_agent(NATURAL, out/'agent')
    program, sums, pins = make_program(original()[0]['__main__.py'], files, prior['pcm-output-armhf'])
    if set(pins) != set(prior) or {k for k in pins if pins[k] != prior[k]} != {'agent'}:
        raise ValueError('unexpected kit changes')
    entry = (HERE/'hear.in').read_text() + """
VOICE_PHASES['FRESH_QUESTION']='Связь прервалась. После сигнала или зелёного кольца повторите только просьбу, без имени.'
""" + (HERE/'cue_entry.in').read_text()
    program = replace_once(program.decode(), "if __name__=='__main__':\n    try:\n        main()",
                           entry.rstrip())
    program = replace_once(program, 'Имя пока не распознано. Можно один раз коснуться средней кнопки.',
                           'Жду имя. Если удобнее, коснитесь средней кнопки один раз.')
    program = replace_once(program, '    seen=display.summary()',
                           '    seen=display.summary() if display.lights else {}')
    program = replace_once(program, 'chandelier=True)', 'chandelier=True,fresh_chandelier=True)')
    program = replace_once(program, 'Одна фраза завершит разговор. Телефон отправит команду только после возврата Алисы.',
                           'Fresh · при сбое до распознавания возможен ещё один сигнал. Тогда повторите просьбу без имени. Автоповтора нет.')
    compile(program, 'fresh-trial', 'exec')
    items['__main__.py'] = program.encode()
    items['DEVICE.sha256'] = sums
    for path in [*NATURAL.glob('*.go'), HERE/'build_fresh.py', HERE/'hear.in', HERE/'cue_entry.in']:
        items['source/natural/'+str(path.relative_to(NATURAL))] = path.read_bytes()
    info = json.loads(items['release.json'])
    sizes = info['file_bytes']
    sizes['agent'] = len(files['agent'])
    info.update(source_zip_sha256=HEAR, sha256=pins, release=sha(sums), fresh_questions=1,
                installer_sha256=sha(items['__main__.py']), payload_bytes=sum(sizes.values()))
    items['release.json'] = (json.dumps(info, indent=2, sort_keys=True)+'\n').encode()
    publish(out, 'Fresh', items, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    build(parser.parse_args().out)
