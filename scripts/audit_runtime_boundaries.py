#!/usr/bin/env python3
"""🩵 Read-only local boundary diagnosis for red Mini2 R4 text logs.

NO device/network interaction, output of raw log, audio or speech content.
This is advisory and never vetoes a build or live trial. Reads file or stdin.
"""
import argparse
import pathlib
import re
import sys

KEYS = (
    "JACOB_FOLLOWUP_GATE_CAL_MEAN",
    "JACOB_FOLLOWUP_GATE_LISTEN_PEAK",
    "JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD",
    "JACOB_FOLLOWUP_READY_AFTER_MS",
    "JACOB_DIALOGUE_TURNS_COMPLETED",
)
NUMERIC = re.compile(r"(?m)^(?P<key>JACOB_[A-Z0-9_]+)=(?P<value>\d+)\s*$")
OLD_GATE_MULTIPLIER = 2
OLD_GATE_MINIMUM = 12
OLD_GATE_STREAK_FRAMES = 3
FRAME_MS = 32

def audit(log: str) -> list[str]:
    # Only strictly enumerated values reach output, never raw content.
    observed = {}
    for match in NUMERIC.finditer(log):
        key=match.group("key")
        if key in KEYS:
            observed[key]=int(match.group("value"))
    bypass = bool(re.search(r"(?m)^JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE\s*$",log))
    success = bool(re.search(r"(?m)^JACOB_V2_TRIAL_COMPLETE\s*$",log))
    restored = bool(re.search(r"(?m)^JACOB_V2_RESTORE=confirmed\s*$",log))
    cal = observed.get("JACOB_FOLLOWUP_GATE_CAL_MEAN")
    peak = observed.get("JACOB_FOLLOWUP_GATE_LISTEN_PEAK")
    above = observed.get("JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD")
    turns = observed.get("JACOB_DIALOGUE_TURNS_COMPLETED")
    out = ["🩵 TG-001 [SOFT]: диагностируем локальный порог второго вопроса."]
    if cal is not None:
        threshold=max(OLD_GATE_MINIMUM,OLD_GATE_MULTIPLIER*cal)
        out.append(f"🩵 Порог старой эвристики: max({OLD_GATE_MINIMUM}, {OLD_GATE_MULTIPLIER}×{cal}) = {threshold}; серия {OLD_GATE_STREAK_FRAMES}×{FRAME_MS} мс.")
        if peak is not None:
            out.append(f"🩵 Наблюдаемый пик блока: {peak}; {'ниже' if peak<threshold else 'не ниже'} старого порога.")
        if above is not None:
            out.append(f"🩵 Превышений старой границы: {above}.")
        if peak is not None and peak<threshold and not bypass:
            out.append("🩵 ВОЗМОЖНЫЙ НАШ БЛОКЕР: локальная эвристика не пропускает ввод, это НЕ ошибка GitHub/Termux/XiaoZhi.")
    elif not bypass:
        out.append("🩵 Для вывода о пороге не хватает калибровки и пиков: причина НЕ установлена.")
    if bypass:
        out.append("🩵 Режим R4diag: местная амплитудная заслонка отключена; её параметры НЕ блокируют текущий второй ввод.")
    if turns is not None:
        out.append(f"🩵 Подтверждено завершённых реплик: {turns}.")
    out.append(f"🩵 Возврат штатной Алисы: {'подтверждён' if restored else 'не подтверждён этим журналом'}.")
    if success:
        out.append("🩵 Полная отметка завершения R4: есть.")
    return out

def main(args=None):
    parser=argparse.ArgumentParser(description="Read-only 🩵 Mini2 numeric threshold audit")
    parser.add_argument("log",nargs="?",help="existing local text log; stdin by default")
    a=parser.parse_args(args)
    source=pathlib.Path(a.log).read_text(encoding="utf-8",errors="replace") if a.log else sys.stdin.read()
    for line in audit(source):
        print(line)
    return 0
if __name__=="__main__":
    raise SystemExit(main())
