"""Private owner checks. Console messages and the device archive contain no answers."""
import hashlib
import json
import secrets

ASK = 'Какой талисман у вымышленного маяка? Назови только два слова.'
READ = 'Прочитай выбранную заметку. Назови только два слова.'
SEED = 'Запомни. Талисман вымышленного маяка — '
COLOURS = ('синий золотой лиловый бархатный зубчатый бумажный круглый медный ночной белый янтарный '
           'небесный лунный солнечный зелёный розовый серебряный полосатый смелый стеклянный '
           'мягкий добрый тихий рыжий красный весёлый мятный летний волшебный сказочный седьмой снежный').split()
THINGS = ('кит дельфин дракон робот компас кораблик маячок кактус кот лев медведь слон сокол '
          'слоник шар тигр ключ тюлень конь орёл заяц фонарь ёж корабль барс попугай стриж '
          'пингвин олень парус зонтик колокол').split()


def make_probe(bridge):
    pair=secrets.choice(COLOURS)+' '+secrets.choice(THINGS)
    salt=secrets.token_hex(16)
    digest=hashlib.sha256((salt+' '+pair.replace('ё','е')).encode()).hexdigest()
    data={'mode':'bridge' if bridge else 'native','salt':salt,'digest':digest}
    print('Проверка отдельная. Выбор света и личные заметки не передаются. Голос и ответы может сохранять сам XiaoZhi.')
    if bridge:
        data['note']=pair
        print('Для проверки MCP создана временная выдуманная заметка. После сигнала произнесите «'+READ+'»')
    else:
        print('После «Джейкоб» и двух нот скажите «'+SEED+pair+'.»')
        print('После первого ответа дождитесь сигнала нового сеанса. Второй вопрос без подсказки — «'+ASK+'»')
    return data


def private_notes(root, mode):
    # No automatic transcript storage, no automatic cloud sync. Until the
    # bridge has owner evidence only a disposable synthetic note can travel.
    path=home_path(root).with_name('notes.json')
    notes=read_private(path) or {}
    if not isinstance(notes,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in notes.items()):
        raise ValueError('notes_file')
    if mode=='remember':
        value=private_input('Сохранить на этом телефоне только эту заметку (Enter — отмена) > ')
        if not value:
            return
        if not value.isprintable():
            raise ValueError('note_format')
        key=secrets.token_hex(4)
        while key in notes:
            key=secrets.token_hex(4)
        notes[key]=value
        raw=json.dumps(notes,ensure_ascii=False).encode()
        if len(raw)>8192:
            raise SystemExit('Места в небольшом блокноте этой пробы недостаточно. Данные не изменены.')
        store_private(path,raw)
        print('NOTE_LOCAL='+key)
    elif mode=='notes':
        if not sys.stdout.isatty():
            raise SystemExit('Личные заметки можно посмотреть только в терминале.')
        if not notes:
            print('Блокнот пуст.')
        for key,value in notes.items():
            print(key,safe_label(value) if not value.isprintable() else value)
    elif mode=='forget_note':
        key=input('Номер локальной заметки для удаления (Enter — отмена) > ').strip()
        if key in notes:
            del notes[key]
            if notes:
                store_private(path,json.dumps(notes,ensure_ascii=False).encode())
            else:
                path.unlink()
                sync_dir(path.parent)
            print('NOTE_DELETED=local')
        else:
            print('Заметки не изменены.')
