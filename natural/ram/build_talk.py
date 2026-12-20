"""Build a standalone voice-only Talk launcher on the verified Fresh RAM kit."""
import argparse
import io
import json
from pathlib import Path
import zipfile

from build import (NATURAL, HERE, build_agent, make_program, manifest, original,
                   publish, replace_once, sha, unpack)

FRESH = 'b074d01acd05cde8b5a3b6c4fc56773381037e1326f943d63eb258ffe9c03c1a'


def build(out):
    base = (NATURAL/'termux/Jacob-Fresh-RAM.zip').read_bytes()
    if sha(base) != FRESH:
        raise ValueError('Fresh pin')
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
    # No smart home credentials, binding loader, light dispatch or delayed action.
    text = program.decode()
    text = text[:text.index('def home_token(')] + text[text.index('def sync_dir('):]
    text = text[:text.index('def owner_file(')] + text[text.index('def remote('):]
    program = (text[:text.index('def main():')] + (HERE/'talk.in').read_text()
               + "\n\n" + text[text.index("if __name__=='__main__':"):])
    program = replace_once(program, 'Имя пока не распознано. Можно один раз коснуться средней кнопки.',
                           'Жду имя. Если удобнее, коснитесь средней кнопки один раз.')
    program = replace_once(program, '    seen=display.summary()',
                           '    seen=display.summary() if display.lights else {}')
    program = replace_once(program, 'В turns входят завершённые ответы и команды LIGHT_FAST без озвучки.',
                           'Сохранено число воспроизведённых ответов за все разговоры.')
    program = replace_once(program, 'Слушаю. Скажите одну команду без имени.', 'Слушаю. Говорите без имени.')
    program = replace_once(program, 'Успешный голосовой запуск не подтверждён.',
                           'Нет итогового счётчика ответов. Такое бывает и при остановке через Ctrl+C.')
    compile(program, 'talk-ram', 'exec')
    for leaf in ('wait_phone.py', 'handoff.py', 'group_light.py', 'light_map.py'):
        items.pop(leaf, None)
    items['__main__.py'] = program.encode()
    items['DEVICE.sha256'] = sums
    for path in [*NATURAL.glob('*.go'), HERE/'build_talk.py', HERE/'talk.in']:
        items['source/natural/'+str(path.relative_to(NATURAL))] = path.read_bytes()
    info = json.loads(items['release.json'])
    sizes = info['file_bytes']
    sizes['agent'] = len(files['agent'])
    info.pop('fresh_questions', None)
    info.pop('trial_wait_seconds', None)
    info.update(source_zip_sha256=FRESH, sha256=pins, release=sha(sums), talk=True, follow_seconds=30,
                installer_sha256=sha(items['__main__.py']), payload_bytes=sum(sizes.values()))
    items['release.json'] = (json.dumps(info, indent=2, sort_keys=True)+'\n').encode()
    publish(out, 'Talk', items, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    build(parser.parse_args().out)
