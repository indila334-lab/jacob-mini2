#!/usr/bin/env python3
"""Compare one fresh phone request with Switch6, without a speaker session."""
import hashlib
from pathlib import Path
import sys
import time

KIT = 'c1d08fac01b5186b096218439b1b601c2f4b8c5f50f1a5732b503472b2736a8a'


def compare(folder, h):
    print('Люстра · три лампы · с телефона без перезапуска Алисы.')
    print('Одна новая команда. Обратного переключения не будет.')
    choice = input('1 — включить, 0 — выключить, Enter — отмена: ').strip()
    if choice not in ('0', '1'):
        print('Отмена. Запросов не было.')
        return 0
    on = choice == '1'
    try:
        token, refs = h.selection(folder)
        api = h.home.Reader(token)
        try:
            key, before = h.group(api, refs)
            print('До команды по данным Яндекса ·', ' / '.join(h.STATE[v] for v in before))
            print('CHANDELIER · GROUP ·', 'включить' if on else 'выключить', flush=True)
            try:
                answers = h.send_once(api, key, refs, on)
            except h.ERRORS:
                answers = ['UNKNOWN'] * 3
        finally:
            api.conn.close()
    except h.ERRORS:
        print('Сверка трёх ламп и группы не завершена. Проверьте доступность люстры.')
        return 1

    after = [None] * 3
    if not all(a in ('AUTH', 'FORBIDDEN', 'RATE_LIMIT') for a in answers):
        time.sleep(0.8)
        for i, ref in enumerate(refs):
            try:
                reader = h.home.Reader(token)
                try:
                    after[i] = h.read_lamp(reader, ref)[1]
                finally:
                    reader.conn.close()
            except h.ERRORS:
                pass
    for i, reply in enumerate(answers):
        print(f'Лампа {i+1} · {reply} · {h.STATE[before[i]]} → {h.STATE[after[i]]}')
    done = answers.count('DONE')
    reached = sum(v is on for v in after)
    moved = sum(a is not on and b is on for a, b in zip(before, after))
    print(f'Подтверждено {done}/3 · нужное состояние {reached}/3 · переход по данным Яндекса {moved}/3')
    print('Сверьте с реальным светом. Повтора не будет.')
    return 0 if done == reached == 3 else 1


def main():
    folder = Path.home()
    kit = folder / 'Jacob-Switch6-RAM.zip'
    if kit.is_symlink() or not kit.is_file() or hashlib.sha256(kit.read_bytes()).hexdigest() != KIT:
        sys.exit('SWITCH6_KIT_ERROR · исходный ZIP не найден или изменён. Свет не трогали.')
    # Import only the checked phone helpers. Never run the ZIP entry point,
    # read a saved voice request or supply a fabricated restore receipt.
    sys.path.insert(0, str(kit))
    import handoff
    return compare(folder, handoff)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit('Остановлено. Если запрос уже ушёл, проверьте свет. Повтора не будет.')
    except (OSError, ImportError):
        sys.exit('Не удалось открыть проверенный комплект на телефоне.')
