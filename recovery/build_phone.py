"""Build one offline Termux installer. No device or network access."""
from pathlib import Path
import argparse
import base64
import gzip
import hashlib
import json
import subprocess

HERE = Path(__file__).resolve().parent
PLAYER = '0948f9ffda5ca75d44a4d9a4ce410abdbe6f68653a20dab750f38da12a30267c'


def build(profile='r4diag'):
    if profile not in ('r4diag', 'r5'):
        raise ValueError(profile)
    r4 = profile == 'r4diag'
    values = dict(VERSION=profile, PLAYER=PLAYER,
                  GO='87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a'
                  if r4 else '8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716',
                  OPTIN='yes_two_turns' if r4 else 'yes_r5_multiturn',
                  EXTRA='' if r4 else 'JACOB_R5_MAX_TURNS=3',
                  TIMEOUT='280' if r4 else '455', TURNS='2' if r4 else '3')

    def render(name):
        source = (HERE / name).read_text()
        for key, value in values.items():
            source = source.replace('@' + key + '@', value)
        return source

    for key in ('controller', 'guardian'):
        script = render(key + '.sh.in')
        subprocess.run(['sh', '-n'], input=script, text=True, check=True)
        values[key.upper()] = "r'''" + script + "'''"
    if r4:
        values.update(WAIT_READY='', RETRY='time.sleep(1)', R5_SUPPORT='', CHECK_BASE='require_baseline()', LOAD_PAYLOAD='payload(source)',
                      ARCHIVE_PHASES='', COLLECT_PHASES='',
                      PROMPT="print('Ждите подсказок. Если журнал недоступен, после остановки Алисы задайте первый вопрос с «Алиса», '\n"
                             "          'затем второй сразу после первого ответа без обращения.', flush=True)")
    else:
        receipt = json.loads((HERE / 'baselines/r4diag/receipt.json').read_text())
        parts = HERE.parent / 'r5/binaries/20261211-ready'
        packed = b''.join((parts / f'go.gz.part{i:03d}').read_bytes() for i in range(17))
        digest = hashlib.sha256(packed).hexdigest()
        if digest != '0f21d5295ae1f488f1acab8818959bf774bcb2cded7597401de00a7b2e9de388':
            raise ValueError('R5 gzip mismatch')
        if hashlib.sha256(gzip.decompress(packed)).hexdigest() != values['GO']:
            raise ValueError('R5 ELF mismatch')
        values.update(BASE_RELEASE=receipt['release'], BASE_RUN=receipt['run'],
                      GZIP_SHA=digest, GZIP=base64.encodebytes(packed).decode())
        values.update(WAIT_READY=render('r5_wait.sh.in'), RETRY='continue',
                      R5_SUPPORT=render('r5_phone.py.in') + '\n\n', CHECK_BASE='base = r5_source()',
                      LOAD_PAYLOAD='r5_payload(base)',
                      ARCHIVE_PHASES="if regular(folder / 'phases.txt'):\n        names.append('phases.txt')\n    ",
                      COLLECT_PHASES="if status.startswith(('release=', 'FAILED', 'GUARDIAN')):\n"
                                     "            r5_diagnostics(ssh, trial, folder)\n        ",
                      PROMPT="print('R5. Дождитесь сигнала первого микрофона. После каждого ответа задайте следующий вопрос без «Алиса».', flush=True)")
    result = render('phone.py.in')
    compile(result, 'install.py', 'exec')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--profile', choices=('r4diag', 'r5'), default='r4diag')
    args = parser.parse_args()
    args.output.write_text(build(args.profile))
