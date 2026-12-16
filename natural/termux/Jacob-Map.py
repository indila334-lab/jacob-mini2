#!/usr/bin/env python3
"""Read-only comparison of local Jacob light bindings and Yandex Home.

Runs on the owner's phone using the standard library. No speaker connection,
no writes, no redirects and no output of raw names, identifiers or API errors.
"""
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys


HOST = 'api.iot.yandex.net'
ON_OFF = 'devices.capabilities.on_off'
KEY = re.compile(r'[a-zA-Z0-9_-]{1,128}')
LIGHT = re.compile(r'devices\.types\.light(?:\.[a-zA-Z0-9_.-]+)?')
FIXED = {'lamp': 'Лампа', 'backlight': 'Подсветка 1', 'backlight2': 'Подсветка 2'}
# Display hints only. These words never select a device or change any alias.
LABELS = {
    'кухня': ('кухня', 'кухню', 'свет на кухне', 'на кухне', 'кухня свет'),
    'коридор': ('коридор', 'свет в коридоре', 'в коридоре', 'коридор свет'),
    'люстра': ('люстра', 'люстру', 'свет люстры'),
    'прихожая': ('прихожая', 'прихожую', 'свет в прихожей'),
    'спальня': ('спальня', 'спальню', 'свет в спальне'),
    'гостиная': ('гостиная', 'гостиную', 'свет в гостиной'),
    'тумбочка': ('тумбочка', 'тумбочку', 'подсветку тумбочки'),
    'картина': ('картина', 'картину', 'подсветку картины'),
}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def settings(home):
    folder = home/'.config'/'jacob-mini2'
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError
    fd = os.open(folder/'lights.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as src:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1 or info.st_size > 8192):
            raise ValueError
        data = src.read(8193)
    if len(data) > 8192:
        raise ValueError
    obj = json.loads(data, object_pairs_hook=unique)
    lights, words, token = obj['lights'], obj.get('words', {}), obj['token']
    if not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,2048}', token) or not lights:
        raise ValueError
    used = set()
    for role, refs in lights.items():
        if role not in FIXED and not re.fullmatch(r'extra[1-9][0-9]*', role):
            raise ValueError
        if not isinstance(refs, list) or not refs:
            raise ValueError
        for ref in refs:
            ident, kind = ref['id'], ref['type']
            if not KEY.fullmatch(ident) or ident in used:
                raise ValueError
            if not LIGHT.fullmatch(kind) and (len(refs) != 1 or kind not in (
                    'devices.types.switch', 'devices.types.socket')):
                raise ValueError
            used.add(ident)
    if any(v not in lights for v in words.values()):
        raise ValueError
    return token, lights, words


class APIError(Exception):
    pass


class Reader:
    def __init__(self, token):
        self.conn = http.client.HTTPSConnection(HOST, timeout=7, context=ssl.create_default_context())
        self.headers = {'Authorization': 'Bearer ' + token}

    def get(self, path):
        if not re.fullmatch(r'user/info|(?:groups|devices)/[a-zA-Z0-9_-]{1,128}', path):
            raise ValueError
        self.conn.request('GET', '/v1.0/' + path, headers=self.headers)
        with self.conn.getresponse() as res:
            if res.status in (401, 403):
                raise APIError('Яндекс отклонил чтение. Токен присылать не нужно.')
            if res.status == 429:
                raise APIError('Яндекс временно ограничил запросы.')
            if res.status == 404 and path != 'user/info':
                self.conn.close()
                return {}
            if res.status != 200:
                raise APIError('Не удалось прочитать данные Яндекса.')
            limit = (4096 if path == 'user/info' else 256) * 1024
            body = res.read(limit + 1)
            if len(body) > limit:
                raise ValueError
        data = json.loads(body, object_pairs_hook=unique)
        if data.get('status') != 'ok':
            raise ValueError
        return data


def names(item):
    return {s.strip().casefold() for s in [item.get('name'), *(item.get('aliases') or [])]
            if isinstance(s, str) and s.strip()}


def hint(values):
    matches = [label for label, choices in LABELS.items() if values.intersection(choices)]
    if not matches:
        # A local nickname can contain an adjective. Render only a fixed
        # generic noun, never the adjective or any other part of the name.
        matches = [label for label in ('тумбочка', 'картина')
                   if any(v.endswith(' ' + noun) for v in values for noun in LABELS[label][:2])]
    return matches[0] if len(matches) == 1 else ''


def index(items):
    return unique([(item['id'], item) for item in items])


def bindings(lights, words):
    for role, refs in sorted(lights.items()):
        aliases = {key.strip().casefold() for key, value in words.items() if value == role}
        title = FIXED.get(role, 'Группа ' + role[5:])
        label = hint(aliases)
        if label:
            title += ' · ' + label
        yield title, refs, aliases


def read_group(api, refs, devices):
    """Mirror Switch2's single common group rule, including exact membership."""
    if len(refs) == 1:
        return devices[0], ''
    common = set.intersection(*({g for g in d.get('groups') or [] if KEY.fullmatch(g)}
                                for d in devices))
    if len(common) != 1:
        return {}, 'по отдельности'
    key = common.pop()
    group = api.get('groups/' + key)
    expected = {r['id']: r['type'] for r in refs}
    actual = group.get('devices') or []
    if (group.get('id') != key or not LIGHT.fullmatch(group.get('type', '')) or
            len(actual) != len(expected) or {d['id']: d['type'] for d in actual} != expected):
        return {}, 'проверь состав группы'
    if group.get('state') != 'online':
        return group, 'группа недоступна'
    if sum(c.get('type') == ON_OFF for c in group.get('capabilities') or []) != 1:
        return group, 'нет общего вкл/выкл'
    return group, ''


def describe(api, refs, selected, rooms, words):
    devices = []
    for ref in refs:
        member = selected.get(ref['id'], {})
        if member.get('type') != ref['type']:
            return 'нет совпадения в доме', f'выбрано {len(refs)} · проверь выбор'
        item = api.get('devices/' + ref['id'])
        if item.get('id') != ref['id'] or item.get('type') != ref['type']:
            return 'устройство не найдено', f'выбрано {len(refs)} · проверь выбор'
        devices.append(item)
    target, note = read_group(api, refs, devices)
    labels = names(target)
    room_ids = {selected[r['id']].get('room') for r in refs}
    room = hint(names(rooms.get(room_ids.pop(), {}))) if len(room_ids) == 1 else ''
    label = hint(labels)
    if not label:
        if words & labels:
            label = 'имя совпало'
        elif room:
            label = 'комната ' + room
        else:
            label = 'имя скрыто'
    online = offline = ready = on = 0
    for item in devices:
        if item.get('state') == 'offline':
            offline += 1
        if item.get('state') != 'online':
            continue
        online += 1
        caps = [c for c in item.get('capabilities') or [] if c.get('type') == ON_OFF]
        if len(caps) == 1 and caps[0].get('retrievable') is True:
            state = caps[0].get('state') or {}
            if state.get('instance') == 'on' and type(state.get('value')) is bool:
                ready += 1
                on += int(state['value'])
    parts = [f'в сети {online} из {len(refs)}']
    if offline:
        parts.append(f'вне сети {offline}')
    if online + offline < len(refs):
        parts.append('часть без данных')
    if ready < online:
        parts.append(f'без статуса вкл/выкл {online-ready}')
    if ready:
        parts.append(f'вкл {on} из {ready}')
    if note:
        parts.append(note)
    if label in LABELS and hint(words) and hint(words) != label:
        parts.append('сверь название')
    return label, ' · '.join(parts)


def report(api, lights, words):
    print('Джейкоб → Яндекс. Только чтение.')
    inventory = api.get('user/info')
    selected = index(inventory['devices'])
    rooms = index(inventory.get('rooms') or [])
    for title, refs, aliases in bindings(lights, words):
        label, state = describe(api, refs, selected, rooms, aliases)
        print(f'{title} → {label}')
        print('  ' + state, flush=True)
    print('Свет и настройки не менялись.')


def main():
    try:
        token, lights, words = settings(Path.home())
    except FileNotFoundError:
        print('На телефоне нет сохранённого выбора света.')
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print('Не удалось безопасно прочитать выбор света. Файл не изменён.')
        return 1
    try:
        api = Reader(token)
        try:
            report(api, lights, words)
        finally:
            api.conn.close()
    except APIError as err:
        print(str(err))
    except (http.client.HTTPException, OSError, ValueError, TypeError, KeyError,
            AttributeError, RecursionError, OverflowError):
        print('Сверка с Яндексом не завершена. Свет и настройки не менялись.')
    else:
        return 0
    print('Только выбор на телефоне, без статуса сети')
    for title, refs, _ in bindings(lights, words):
        print(f'{title} · {len(refs)} шт.')
    return 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit('Чтение остановлено.')
