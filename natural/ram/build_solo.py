"""Publish the exact Talk voice binaries with a phone-independent RAM controller."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import zipfile

from build import HERE, NATURAL, make_program, manifest, original, publish, replace_once, sha, unpack

TALK = '435de5af6f17785063458d22d649cb5a6a54fd46f8a5fa46f6c1b33fc2dd5e4e'


def scripts(files):
    common = files['common.sh'].decode().split('# This trial has a phone-only archive.')[0]
    files['common.sh'] = (common + (HERE/'solo_ready.sh').read_text()).encode()
    controller = replace_once(files['controller.sh'].decode(), 'last_phone=; phone_quiet=0',
                              'solo=no; pending=0')
    files['controller.sh'] = replace_once(controller, 'phone_present || fail phone_lost',
                                          'handover || fail handover_incomplete').encode()
    trial = replace_once(files['trial.sh'].decode(), ' poll|stop)', ' poll|stop|detach)')
    trial = replace_once(trial, '''   echo "$4" > "$d/phone"
   echo ACTIVE''', '''   if [ "$1" = detach ] && local_ready && [ ! -f "$d/request" ]; then
    : > "$d/request"
   fi
   if plain "$d/solo" && [ "$(cat "$d/solo")" = "$run" ] && local_ready; then
    echo SOLO_READY
   else
    echo ACTIVE
   fi''')
    files['trial.sh'] = trial.encode()
    for name in ('controller.sh', 'trial.sh', 'common.sh'):
        subprocess.run(['sh', '-n'], input=files[name], check=True)
        if b'phone_present' in files[name] or b'/etc/init.d' in files[name]:
            raise ValueError(name)


def build(out):
    base = (NATURAL/'termux/Jacob-Talk-RAM.zip').read_bytes()
    if sha(base) != TALK:
        raise ValueError('Talk pin')
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        items = {name: z.read(name) for name in z.namelist()}
    if items.pop('SHA256SUMS') != manifest(items):
        raise ValueError('source inventory')
    files, prior, sums = unpack(items['__main__.py'])
    if sums != items['DEVICE.sha256']:
        raise ValueError('source kit')
    scripts(files)
    packed, sums, pins = make_program(original()[0]['__main__.py'], files, prior['pcm-output-armhf'])
    if set(pins) != set(prior) or {k for k in pins if pins[k] != prior[k]} != {
            'controller.sh', 'common.sh', 'trial.sh'}:
        raise ValueError('unexpected changes to Talk')
    # Preserve the reviewed Talk phone helper functions, including the exclusion
    # of home credentials. Only replace the packed kit and lifecycle commands.
    src = items['__main__.py'].decode()
    def constants(text):
        return text[text.index('PINS = '):text.index('def root():')]
    src = replace_once(src, constants(src), constants(packed.decode()))
    src = replace_once(src, "mode in ('trial','poll','stop')", "mode in ('trial','poll','stop','detach')")
    src = src[:src.index('def stock_ready(')] + (HERE/'solo.in').read_text()
    compile(src, 'solo', 'exec')
    items['__main__.py'] = src.encode()
    items['DEVICE.sha256'] = sums
    for name in ('build_solo.py', 'solo.in', 'solo_ready.sh'):
        items['source/natural/ram/'+name] = (HERE/name).read_bytes()
    info = json.loads(items['release.json'])
    sizes = {k: len(v) for k,v in files.items()}
    sizes.update({'SHA256SUMS': len(sums), 'pcm-output-armhf': info['file_bytes']['pcm-output-armhf']})
    info.update(source_zip_sha256=TALK, sha256=pins, release=sha(sums), phone_after_ready=False,
                installer_sha256=sha(items['__main__.py']), file_bytes=sizes, payload_bytes=sum(sizes.values()))
    items['release.json'] = (json.dumps(info, indent=2, sort_keys=True)+'\n').encode()
    publish(out, 'Solo', items, info)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    build(parser.parse_args().out)
