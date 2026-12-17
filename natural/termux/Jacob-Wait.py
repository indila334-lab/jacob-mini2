#!/usr/bin/env python3
"""Phone-only timing trial. Run the exact Switch6 kit already on the phone."""
import hashlib
import os
from pathlib import Path
import runpy
import sys
import time

KIT = 'c1d08fac01b5186b096218439b1b601c2f4b8c5f50f1a5732b503472b2736a8a'
WAIT = 30
CANCEL_WINDOW = 3  # Already included in the pinned Switch6 handoff.
GROUP_CHECK_BUDGET = 5  # Reserve time inside WAIT for the four read-only requests.
EXPIRES = 60


def clock():
    # Include time spent suspended on Android.
    if hasattr(time, 'CLOCK_BOOTTIME'):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()


def delayed(send, folder, archive, plan, receipt, ready, start):
    # The original trial supplies a receipt only after checking run, release,
    # result hash, stock restoration and private archive readback.
    if not receipt or receipt['end'] not in ('REQUEST_ON', 'REQUEST_OFF') or receipt['turns'] != 1:
        print('Точной команды люстре нет. Свет не меняли.')
        return
    direction = 'включить' if receipt['end'] == 'REQUEST_ON' else 'выключить'
    print(f'Люстра · {direction} · ожидание {WAIT} с после проверки возврата Алисы. Ctrl+C — отмена.', flush=True)

    def current():
        elapsed = clock() - start
        if elapsed < 0 or elapsed > EXPIRES:
            print(f'BOUNDARY_WAIT01_BLOCKED · прошло {elapsed:.1f} с, предел {EXPIRES} с. Отмена.', flush=True)
            return False
        return True

    for remaining in (20, 10, CANCEL_WINDOW + GROUP_CHECK_BUDGET):
        if clock() - start >= WAIT - remaining:
            continue
        time.sleep(max(0, WAIT - remaining - (clock() - start)))
        if not current():
            return
        if remaining in (20, 10):
            print(f'До проверки люстры примерно {remaining} с.', flush=True)

    def final_check():
        # The original rechecks the pinned group immediately before this
        # callback, then sends at most one POST if the callback succeeds.
        # Include the archive, Switch6 cancellation window and group reads
        # in the deadline. Keep the final stock/mute check next to the POST.
        time.sleep(max(0, WAIT - (clock() - start)))
        if not current() or not ready() or not current():
            return False
        elapsed = clock() - start
        if not WAIT <= elapsed <= EXPIRES:
            print(f'BOUNDARY_WAIT01_BLOCKED · прошло {elapsed:.1f} с, окно {WAIT}–{EXPIRES} с.')
            return False
        print(f'HANDOFF_DELAY · от первого подтверждения возврата до отправки {elapsed:.3f} с.', flush=True)
        return True

    return send(folder, archive, plan, receipt, final_check)


def trial(main, handoff):
    # Only this invocation of the pinned phone client is wrapped. The
    # timestamp alone never authorizes an action. Switch6 must still verify
    # the complete receipt and publish the archive before calling timed().
    namespace = main.__globals__
    manage = namespace['manage']
    original = handoff.after_restore
    first = None
    consumed = False

    def observe(ssh, run, mode, *args, **kwargs):
        nonlocal first
        text = manage(ssh, run, mode, *args, **kwargs)
        if mode == 'poll' and first is None:
            lines = text.splitlines()
            if len(lines) >= 4 and lines[0] == 'SAVED' and lines[3] == 'STOCK_RESTORE=confirmed':
                first = (run, clock())
        return text

    def timed(folder, archive, plan, receipt, ready):
        nonlocal consumed
        if consumed or first is None or not receipt or receipt.get('run') != first[0]:
            print('Нет нового подтверждённого запуска. Команду не отправляю.')
            return
        consumed = True
        return delayed(original, folder, archive, plan, receipt, ready, first[1])

    try:
        namespace['manage'] = observe
        handoff.after_restore = timed
        print('WAIT01 · одна просьба люстре. После возврата Алисы не закрывайте Termux.', flush=True)
        main()
    finally:
        namespace['manage'] = manage
        handoff.after_restore = original


def main():
    kit = Path.home() / 'Jacob-Switch6-RAM.zip'
    if kit.is_symlink() or not kit.is_file() or hashlib.sha256(kit.read_bytes()).hexdigest() != KIT:
        sys.exit('SWITCH6_KIT_ERROR · нет исходного проверенного ZIP. Запуска не было.')
    args = sys.argv[1:]
    recovery = len(args) == 2 and args[0] in ('--resume', '--rollback')
    if args != ['--trial'] and not recovery:
        sys.exit('Укажите --trial для новой пробы или --resume ID для чтения результата.')
    sys.path.insert(0, str(kit))
    if recovery:
        runpy.run_path(str(kit), run_name='__main__')
        return
    import handoff
    run = runpy.run_path(str(kit))['main']
    sys.argv = [str(kit), '--trial', '--chandelier']
    trial(run, handoff)


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('Остановлено. Если запуск начался, проверьте возврат Алисы через --resume с его ID.')
    except Exception as exc:
        sys.exit('WAIT_ERROR=' + type(exc).__name__ + ' · Если запуск начался, проверьте возврат Алисы через --resume с его ID.')
