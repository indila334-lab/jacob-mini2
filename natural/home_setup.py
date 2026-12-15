"""Private, interactive Yandex Home setup. No secrets in command lines or logs."""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit
import warnings

APP = 'https://oauth.yandex.ru/client/new/'
AUTHORIZE = 'https://oauth.yandex.ru/authorize?response_type=token&client_id='
HOME_INFO = 'https://api.iot.yandex.net/v1.0/user/info'
LIGHT_TYPES = ('devices.types.light', 'devices.types.switch', 'devices.types.socket')
LIGHT_ROLES = (('lamp','лампа'), ('backlight','первая подсветка'), ('backlight2','вторая подсветка'))


class NoHomeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def home_token(value):
    value = value.strip()
    if value.startswith('https://'):
        url = urlsplit(value)
        if url.netloc != 'oauth.yandex.ru' or url.path != '/verification_code':
            raise ValueError('home_token')
        tokens = parse_qs(url.fragment).get('access_token', [])
        value = tokens[0] if len(tokens)==1 else ''
    if not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,2048}', value):
        raise ValueError('home_token')
    return value


def private_input(prompt):
    if not sys.stdin.isatty():
        raise SystemExit('Откройте Termux, чтобы вводить данные без эха.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt).strip()
        except getpass.GetPassWarning:
            raise SystemExit('Защищённый ввод недоступен. Настройка отменена.')


def open_official(url):
    browser = shutil.which('termux-open-url') or shutil.which('xdg-open')
    if browser:
        try:
            if subprocess.run([browser, url], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=7).returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    # App ID is public, but avoid putting it in the console.
    if url.startswith(AUTHORIZE):
        print('Откройте в браузере ' + AUTHORIZE + 'ВАШ_CLIENT_ID')
    else:
        print(url)


def authorize_home():
    print('Нужно однократное разрешение Яндекса для света. Вводите данные только здесь.')
    print('В браузере выберите «Для доступа к API или отладки», укажите название, почту и только права iot:view и iot:control.')
    print('Нужен аккаунт из «Дома с Алисой». Пароль и Client secret сюда вводить не нужно.')
    choice=input('Enter — открыть регистрацию, 1 — уже есть Client ID, 2 — уже есть токен, 0 — пропустить > ').strip()
    if choice=='0':
        return None
    if choice not in ('','1','2'):
        raise ValueError('home_choice')
    if choice!='2':
        if not choice:
            open_official(APP)
        cid=private_input('Client ID приложения (Enter — отмена) > ')
        if not cid:
            return None
        if not re.fullmatch('[a-zA-Z0-9_-]{1,128}',cid):
            raise ValueError('home_client_id')
        print('Разрешите доступ в Яндексе, скопируйте выданный токен и вернитесь в Termux.')
        open_official(AUTHORIZE+cid)
    raw=private_input('Вставьте OAuth-токен (ввод скрыт, Enter — отмена) > ')
    return home_token(raw) if raw else None


def fetch_home(token):
    request = urllib.request.Request(HOME_INFO, headers={'Authorization':'Bearer '+home_token(token)})
    try:
        # Certificates must validate. No redirect, proxy or fallback to plain HTTP.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoHomeRedirect())
        with opener.open(request,timeout=12) as res:
            data=json.loads(res.read(4*1024*1024))
        if not isinstance(data, dict) or data.get('status')!='ok' or not isinstance(data.get('devices'),list):
            raise ValueError('home_inventory')
        return data
    except urllib.error.HTTPError as err:
        err.close()
        if err.code in (401,403):
            raise SystemExit('Яндекс отклонил доступ. Проверьте iot:view и iot:control, затем повторите --home.')
        raise SystemExit('Яндекс не вернул список устройств. Повторите --home позднее.')
    except (OSError,ValueError,TypeError):
        raise SystemExit('Не удалось получить устройства из Яндекса. Повторите --home позднее.')


def safe_label(value):
    # Local-only display. Never echo device IDs, terminal escapes or control codes.
    return ''.join(ch for ch in str(value or '') if ch.isprintable())[:64].strip()


def is_light(kind):
    return kind==LIGHT_TYPES[0] or kind.startswith('devices.types.light.')


def suitable(device):
    kind=device.get('type','')
    return (re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',device.get('id','')) and
            (kind in LIGHT_TYPES or is_light(kind)))


def choices_for(data):
    rooms={r.get('id'):safe_label(r.get('name')) for r in data.get('rooms',[])}
    devices={d['id']:d for d in data['devices'] if suitable(d) and
             sum(cap.get('type')=='devices.capabilities.on_off' and cap.get('retrievable') is True
                 for cap in d.get('capabilities',[]))==1}
    choices=[]
    def add(name,members):
        where=sorted({rooms.get(d.get('room'),'') for d in members})
        label=safe_label(name)+'   '+', '.join(s for s in where if s)
        if len(members)>1:
            label+=f'   (группа, {len(members)} шт.)'
        elif not is_light(members[0]['type']):
            label+='   (выключатель или розетка)'
        choices.append((label,[{'id':d['id'],'type':d['type']} for d in members]))
    for g in data.get('groups',[]):
        ids=g.get('devices',[])
        # Pin the complete light group. Never add a future member automatically.
        if (ids and len(set(ids))==len(ids) and is_light(g.get('type','')) and
            all(k in devices and is_light(devices[k]['type']) for k in ids)):
            add(g.get('name'),[devices[k] for k in ids])
    for d in devices.values():
        add(d.get('name'),[d])
    return choices


def select_lights(data):
    choices=choices_for(data)
    if not choices:
        raise SystemExit('Нет светильников с доступным состоянием вкл/выкл. Проверьте выбранный дом в Яндексе.')
    print('Группу выбирайте одним номером. Если её нет, укажите номера отдельных ламп через пробел.')
    for i, (label,_) in enumerate(choices,1):
        print(i, label)
    selected, words={}, {}
    used=set()
    reserved={'лампу','лампочку','подсветку','лампу и подсветку','лампочку и подсветку','подсветку и лампу','обе подсветки','две подсветки','первую подсветку','вторую подсветку'}
    print('Выбор не меняет названия в Яндексе. Можно пропускать пункты и добавлять другие группы. Дополнительные названия через запятую.')
    def choose(role,label,extra=False):
        while True:
            x=input(f'Номер устройства или группы «{label}» (Enter — {"готово" if extra else "пропуск"}) > ').strip()
            if not x:
                return False
            indices=x.replace(',',' ').split()
            if not indices or not all(n.isdecimal() and 1<=int(n)<=len(choices) for n in indices):
                print('Нужны номера из списка.')
                continue
            picked=[choices[int(n)-1] for n in indices]
            title=' + '.join(k for k,_ in picked)
            members=[member for _,part in picked for member in part]
            if len({d['id'] for d in members})!=len(members):
                print('Лампа повторяется. Укажите группу один раз.')
                continue
            if len(members)>1 and any(not is_light(d['type']) for d in members):
                print('Вместе можно выбирать только лампы.')
                continue
            if any(d['id'] in used for d in members):
                print('Эта лампа уже выбрана, в том числе в составе группы.')
                continue
            if any(not is_light(d['type']) for d in members):
                if input('Это выключатель или розетка. Если он управляет только светом, введите СВЕТ > ').strip()!='СВЕТ':
                    continue
            print(title)
            while True:
                prompt='Как скажете после «включи»? ' + ('Введите название > ' if extra else 'Enter — оставить только «'+label+'» > ')
                name=' '.join(input(prompt).lower().split())
                if not name and not extra:
                    break
                aliases={k.strip() for k in name.split(',')}
                if any(alias in reserved or alias in words or not re.fullmatch('[а-яёa-z0-9][а-яёa-z0-9 -]{0,62}',alias) for alias in aliases):
                    print('Нужно отдельное название без знаков препинания. Например, «свет у окна».')
                    continue
                for alias in aliases:
                    words[alias]=role
                break
            selected[role]=members
            used.update(d['id'] for d in members)
            return True
    total=len({d['id'] for _,group in choices for d in group})
    for role, name in LIGHT_ROLES:
        if len(used)==total:
            break
        if role=='backlight2' and 'backlight' not in selected:
            continue
        choose(role,name)
    i=1
    while len(used)<total and choose('extra'+str(i),'другой свет',True):
        i+=1
    return selected,words


def home_path(root):
    return Path(root)/'.config'/'jacob-mini2'/'lights.json'


def store_private(path,data):
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('private_path')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    path.parent.chmod(0o700)
    tmp=path.with_name('.save-'+secrets.token_hex(12))
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp,path)
            sync_dir(path.parent)
        finally:
            tmp.unlink(missing_ok=True)


def sync_dir(folder):
    fd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_private(path):
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('private_path')
    if not path.exists():
        return None
    f=path.stat()
    if not stat.S_ISREG(f.st_mode) or f.st_nlink!=1 or f.st_uid!=os.getuid() or stat.S_IMODE(f.st_mode)!=0o600 or f.st_size>8192:
        raise ValueError('private_permissions')
    return json.loads(path.read_bytes())


def setup_home(root):
    path=home_path(root)
    existing=read_private(path)
    token=None
    if existing and input('Enter — заново выбрать свет, 1 — заменить разрешение > ').strip()=='':
        token=home_token(existing['token'])
    if not token:
        token=authorize_home()
    if not token:
        return
    selected,words=select_lights(fetch_home(token))
    if not selected:
        print('Список оставлен без изменений.')
        return
    data=json.dumps({'token':token, 'lights':selected,'words':words},ensure_ascii=False,sort_keys=True).encode()
    if len(data)>8192:
        raise SystemExit('Слишком много устройств для одного комплекта. Начните с нужных групп.')
    store_private(path, data)
    print('HOME_CONFIGURED='+','.join(sorted(selected))+'  Свет не переключался.')


def trial_home(root):
    path=home_path(root)
    if not path.exists() and sys.stdin.isatty() and input(
            'Настроить свет через «Дом с Алисой» до голосовой пробы? 1 — да, Enter — пока только голос > ').strip()=='1':
        setup_home(root)
    home=read_private(path)
    if home is None:
        print('HOME_DISABLED  Подключить свет отдельно можно через --home.')
        return None
    lights=home['lights']
    if not isinstance(lights, dict) or not lights or any(not re.fullmatch('lamp|backlight2?|extra[1-9][0-9]*',k) for k in lights):
        raise ValueError('home_config')
    used=set()
    for members in lights.values():
        if not isinstance(members,list) or not members:
            raise ValueError('home_members')
        for d in members:
            if (not isinstance(d,dict) or set(d)!={'id','type'} or not suitable(d) or
                d['id'] in used or (len(members)>1 and not is_light(d['type']))):
                raise ValueError('home_member')
            used.add(d['id'])
    words=home.get('words',{})
    if not isinstance(words,dict) or any(v not in lights for v in words.values()):
        raise ValueError('home_words')
    print('HOME_READY='+','.join(sorted(lights)))
    if 'backlight2' in lights:
        print('Назовите подсветку, скажите «первую подсветку», «вторую подсветку» или «обе подсветки».')
    print('Проверяйте «Включи …» и «Выключи …» с выбранными названиями. Сверяйте с реальным светом.')
    return {'token':home_token(home['token']), 'lights':lights,'words':words}
