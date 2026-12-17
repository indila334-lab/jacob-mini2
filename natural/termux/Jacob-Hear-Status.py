"""Read the terminal markers of a finished Hear observation. No trial or polling."""
import hashlib
import json
from pathlib import Path
import re
import runpy
import sys

KIT = '959d62bf9de459efbc90391a547617f8e253259ae8c76c3501ba7e234e1e683a'

# Only terminal files in a prior run. Do not call manage: polling a live trial
# would renew its phone heartbeat. Never read credentials, speech or logs.
READ = r"""
plain() { [ -f "$1" ] && [ ! -L "$1" ]; }
if [ ! -d "$base" ] || [ -L "$base" ] || [ ! -d "$d" ] || [ -L "$d" ]; then
 echo NO_RAM; exit 0
fi
plain "$base/release" && [ "$(cat "$base/release")" = "$release" ] || exit 22
if ! plain "$d/exit" || ! plain "$d/finished"; then echo NOT_FINISHED; exit 0; fi
value() {
 if plain "$d/$1"; then head -c 112 "$d/$1"; fi
}
rc=$(value go-exit)
case "$rc" in ''|*[!0-9]*|????*) rc=unknown;; esac
echo "exit=$rc"
state=$(value state)
case "$state" in
 OFFLINE|MUTED|SOURCE_RELEASE_ACK|SOURCE_RELEASE_FAILED|END_PAUSE|END_BUTTON|CAPTURE_FAILED|PLAYBACK_FAILED|REQUEST_CANCEL|REQUEST_ON|REQUEST_OFF) ;;
 *) state=unknown;;
esac
echo "state=$state"
cue=$(value cue)
case "$cue" in CUE_NOTES|CUE_LED|CUE_TERMINAL) ;; *) cue=unknown;; esac
echo "cue=$cue"
"""

EXPLAIN = {
    'OFFLINE': 'Сбой обмена с XiaoZhi. Точная причина в Hear не сохранилась.',
    'SOURCE_RELEASE_ACK': 'Микрофон освобождён. Следующий этап не записан.',
    'SOURCE_RELEASE_FAILED': 'Нет подтверждения освобождения микрофона.',
    'MUTED': 'Сработала проверка выключения микрофона.',
    'CAPTURE_FAILED': 'Сбой получения звука.',
    'PLAYBACK_FAILED': 'Сбой воспроизведения.',
}


def report(text):
    if text == 'NO_RAM':
        return 'Следа пробы в RAM уже нет. Повторять её не нужно.'
    if text == 'NOT_FINISHED':
        return 'Нет отметки завершения. Проверка остановлена.'
    match = re.fullmatch(r'exit=([0-9]{1,3}|unknown)\nstate=(OFFLINE|MUTED|SOURCE_RELEASE_ACK|SOURCE_RELEASE_FAILED|END_PAUSE|END_BUTTON|CAPTURE_FAILED|PLAYBACK_FAILED|REQUEST_CANCEL|REQUEST_ON|REQUEST_OFF|unknown)\ncue=(CUE_NOTES|CUE_LED|CUE_TERMINAL|unknown)', text)
    if not match:
        raise ValueError
    rc, state, cue = match.groups()
    note = EXPLAIN.get(state, 'Последняя отметка не объясняет сбой.')
    if rc == '7':
        note = 'Агент не смог сохранить итог ввода.'
    elif rc == '6' and state == 'SOURCE_RELEASE_ACK':
        note += ' Нельзя различить пустой текст, отсутствие текста или прерывание ожидания.'
    return f'HEAR_STATUS exit={rc} state={state} cue={cue}\n{note}'


def main(run):
    kit = Path.home()/'Jacob-Hear-RAM.zip'
    if not re.fullmatch('[a-f0-9]{24}',run) or kit.is_symlink() or hashlib.sha256(kit.read_bytes()).hexdigest()!=KIT:
        raise ValueError
    app = runpy.run_path(str(kit))  # never __main__
    receipt = app['root']()/('observation-'+run)/'observation.json'
    expected = dict(run=run,release=app['RELEASE'],accepted=False,diagnostic=['JACOB_ERROR=agent_exit'])
    if receipt.parent.is_symlink() or receipt.is_symlink() or receipt.read_bytes()!=(json.dumps(expected,sort_keys=True)+'\n').encode():
        raise ValueError
    cmd = app['paths'](run)+'release='+app['RELEASE']+'\n'+READ
    print(report(app['remote'](app['connection'](None), cmd)),flush=True)


if __name__ == '__main__':
    print('Hear · только чтение. Свет, микрофон и службы не затрагиваются.',flush=True)
    try:
        main(sys.argv[1] if len(sys.argv)==2 else '')
    except (OSError,ValueError,KeyError,EOFError):
        sys.exit('Не удалось сверить комплект, наблюдение или ответ. Повторять пробу не нужно.')
