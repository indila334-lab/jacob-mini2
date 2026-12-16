"""One explicit phone-side group command. No SSH, capture or service changes."""
import http.client
import json
from pathlib import Path
import sys
import time

import light_map as home  # Published Jacob-Map.py, bundled unchanged.

ERRORS = (OSError, http.client.HTTPException, ValueError, KeyError, TypeError,
          AttributeError, RecursionError, OverflowError, home.APIError)
LABELS = {'коридор', 'свет в коридоре', 'в коридоре', 'коридор свет'}
STATE = {True: 'вкл', False: 'выкл', None: 'нет данных'}


def read_lamp(api, ref):
    lamp = api.get('devices/' + ref['id'])
    if lamp.get('id') != ref['id'] or lamp.get('type') != ref['type']:
        raise ValueError
    if lamp.get('state') != 'online':
        return lamp, None
    cap, = [c for c in lamp['capabilities'] if c['type'] == home.ON_OFF]
    state = cap['state']
    if cap.get('retrievable') is not True or state.get('instance') != 'on' or type(state.get('value')) is not bool:
        raise ValueError
    return lamp, state['value']


def target(api, refs):
    samples = [read_lamp(api, ref) for ref in refs]
    lamps, before = zip(*samples)
    print('До команды по данным Яндекса ·', ' / '.join(STATE[x] for x in before))
    if None in before:
        raise ValueError
    group, note = home.read_group(api, refs, lamps)
    if note or not home.names(group).intersection(LABELS):
        raise ValueError
    return group['id'], before


def status(item):
    result = item.get('action_result', {})
    if not result.get('error_code') and result.get('status') in (None, 'DONE'):
        cap, = item['capabilities']
        if cap['type'] != home.ON_OFF or cap['state']['instance'] != 'on':
            raise ValueError
        result = cap['state']['action_result']
        if result.get('status') == 'DONE' and not result.get('error_code'):
            return 'DONE'
    return {'DEVICE_UNREACHABLE': 'UNREACHABLE', 'DEVICE_OFFLINE': 'OFFLINE',
            'ACTION_FORBIDDEN': 'FORBIDDEN', 'DEVICE_BUSY': 'BUSY'}.get(result.get('error_code'), 'ERROR')


def send_once(api, group_id, refs, on):
    action = {'state': {'instance': 'on', 'value': on}, 'type': home.ON_OFF}
    body = json.dumps({'actions': [action]}, separators=(',', ':')).encode()
    api.conn.request('POST', '/v1.0/groups/' + group_id + '/actions', body=body,
                     headers={**api.headers, 'Content-Type': 'application/json'})
    with api.conn.getresponse() as res:
        if res.status != 200:
            error = {401: 'AUTH', 403: 'FORBIDDEN', 429: 'RATE_LIMIT'}.get(res.status, 'HTTP_ERROR')
            return [error, error]
        data = res.read(262145)
    if len(data) > 262144:
        raise ValueError
    reply = json.loads(data, object_pairs_hook=home.unique)
    if reply['status'] != 'ok':
        raise ValueError
    by_id = home.index(reply['devices'])
    if set(by_id).difference(ref['id'] for ref in refs):
        raise ValueError
    results = []
    for ref in refs:
        item = by_id.get(ref['id'])
        try:
            results.append(status(item) if item else 'MISSING')
        except ERRORS:
            results.append('INVALID')
    return results


def compare(token, lights, words, on):
    refs = lights['extra3']
    labels = {s.strip().casefold() for s, role in words.items() if role == 'extra3'}
    if len(refs) != 2 or not labels.intersection(LABELS):
        raise ValueError
    api = home.Reader(token)
    try:
        group_id, before = target(api, refs)
        print('CORRIDOR · одна команда ·', 'включить' if on else 'выключить', flush=True)
        try:
            answers = send_once(api, group_id, refs, on)
        except ERRORS:
            answers = ['UNKNOWN', 'UNKNOWN']
    finally:
        api.conn.close()

    # A lost acknowledgement must never trigger a second write.
    after = [None, None]
    if answers[0] not in ('AUTH', 'RATE_LIMIT', 'FORBIDDEN') or answers[0] != answers[1]:
        time.sleep(0.8)
        for i, ref in enumerate(refs):
            try:
                reader = home.Reader(token)
                try:
                    after[i] = read_lamp(reader, ref)[1]
                finally:
                    reader.conn.close()
            except ERRORS:
                pass
    for i, answer in enumerate(answers):
        print(f'Лампа {i+1} · {answer} · {STATE[before[i]]} → {STATE[after[i]]}')
    done = answers.count('DONE')
    matched = sum(v is on for v in after)
    changed = sum(a is not on and b is on for a, b in zip(before, after))
    print(f'Подтверждено {done}/2 · нужное состояние {matched}/2 · переход по данным Яндекса {changed}/2')
    if done != 2 or matched != 2:
        print('PARTIAL · Полного подтверждения нет. Повтора не было.')
        return 1
    if not changed:
        print('Команда принята. Яндекс показывал это состояние ещё до команды.')
    print('Сверьте с фактическим светом. Номера условные.')
    return 0


def main():
    print('Джейкоб · коридор · две лампы. Алиса остаётся включённой.')
    print('Одна команда без автоматического возврата света.')
    try:
        choice = input('1 — включить, 0 — выключить, Enter — отмена: ').strip()
        if choice not in ('0', '1'):
            print('Отменено. Команд не было.')
            return 0
        return compare(*home.settings(Path.home()), choice == '1')
    except (KeyboardInterrupt, EOFError):
        print('Остановлено. Если команда уже отправлена, проверьте свет.')
    except ERRORS:
        print('Не удалось завершить проверку. Проверьте выбор коридора, состав группы и доступность ламп.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
