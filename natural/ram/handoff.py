"""One fresh, verified intent. Never launch this path from resume or rollback."""
import json
import os
import time

from group_light import ERRORS, STATE, home, read_lamp, send_once

LABELS = {'люстра', 'люстру', 'свет люстры'}
DIRECTION = {'REQUEST_ON': True, 'REQUEST_OFF': False}


def selection(folder):
    token, lights, words = home.settings(folder)
    refs = lights['extra1']
    if len(refs) != 3 or not any(k.strip().casefold() in LABELS and v == 'extra1' for k,v in words.items()):
        raise ValueError
    return token, refs


def group(api, refs):
    lamps, before = zip(*(read_lamp(api, r) for r in refs))
    item, note = home.read_group(api, refs, lamps)
    if None in before or note or not home.names(item).intersection(LABELS):
        raise ValueError
    return item['id'], before


def prepare_lights(folder):
    try:
        token, refs = selection(folder)
        api = home.Reader(token)
        try:
            key, _ = group(api, refs)
        finally:
            api.conn.close()
        return token, refs, key
    except ERRORS:
        raise SystemExit('Люстра · не сверены три лампы и их группа. Голосовая проба не начата.') from None


def after_restore(folder, archive, plan, receipt, ready):
    # The caller has already verified and archived this live run. Consume it
    # only here. No stored receipt, delayed job or reconnect may send a POST.
    if not receipt or receipt['end'] not in DIRECTION or receipt['turns'] != 1:
        print('Люстра · точной команды нет. Свет не меняли.')
        return
    on = DIRECTION[receipt['end']]
    token, refs, key = plan
    path = archive / ('handoff-' + receipt['run'] + '.json')
    try:
        with path.open('x',encoding='utf-8') as out:
            print('Люстра ·', 'включить' if on else 'выключить',
                  '· Ctrl+C в течение 3 секунд отменит действие.',flush=True)
            time.sleep(3)
            if selection(folder) != (token,refs):
                raise ValueError
            api = home.Reader(token)
            try:
                current, before = group(api, refs)
                if current != key or not ready():
                    raise ValueError
                print('HANDOFF · Алиса вернулась. Отправляю одну команду люстре.',flush=True)
                try:
                    answers = send_once(api,key,refs,on)
                except ERRORS:
                    answers = ['UNKNOWN']*3
            finally:
                api.conn.close()
            after = [None]*3
            if not all(v in ('AUTH','RATE_LIMIT','FORBIDDEN') for v in answers):
                time.sleep(0.8)
                for i, ref in enumerate(refs):
                    try:
                        reader = home.Reader(token)
                        try:
                            after[i] = read_lamp(reader,ref)[1]
                        finally:
                            reader.conn.close()
                    except ERRORS:
                        pass
            for i, answer in enumerate(answers):
                print(f'Лампа {i+1} · {answer} · {STATE[before[i]]} → {STATE[after[i]]}')
            done = answers.count('DONE')
            matched = sum(v is on for v in after)
            changed = sum(a is not on and b is on for a,b in zip(before,after))
            print(f'Подтверждено {done}/3 · нужное состояние {matched}/3 · переход по данным Яндекса {changed}/3')
            print('Сверьте с люстрой. Повтора не будет.')
            json.dump(dict(request=receipt['end'],answers=answers,matched=matched,changed=changed),out)
            out.flush()
            os.fsync(out.fileno())
    except FileExistsError:
        print('Эта проба уже обработана. Повтора не будет.')
    except ERRORS:
        print('Проверка люстры прервана. Повтора не будет. Сверьте с реальным светом.')
