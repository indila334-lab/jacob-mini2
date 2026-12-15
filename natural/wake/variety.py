"""Generate additional artificial variations (no cloned voices) with eSpeak NG."""
import ctypes as c
from pathlib import Path
import random

import espeakng_loader
import numpy as np
from scipy import signal
from synthesize import NEAR, TEST, POS

EXTRA = """джазовый концерт|жаркий день|джинсы|журнал|шейка|жёлтый шар|джунгли|чайки|чайник кипит|животное|желаю счастья|человеку|чайку выпить|проверь|здесь|снова|якобы|я дома|волшебство|сжечь|джинн|цветок|мячик|шепчет|щенок|картинка|режим сна|Джейк, расскажи|щётка|чайка|пчёлка|шторм|девчонки|Джерри|чего ты хочешь|что там происходит|смайлик|слушай|Женя ответь|чай с молоком|наш случай|на улице|заведём будильник|бомба|ставь на паузу|я сейчас|я иду|восемь часов|чья собака|яркий|звонок|подсказка|всё в порядке|подожди-ка|Джекки|откуда ты|где мой ключ|надо же|не сердись|надёжный|шутка|скинь адрес|ищи|я вернулась|дизайн|сначала|объясни|джинсовый|Женечка|желаешь|Джонни|диалог|кто же|чай остыл|копейка|жечь|почта|чайная ложка|где кнопка|чей номер|ей помогли|никакой|лекция|сжато|информация|никто|ничто|забота|я всё|дверь открой|джойстик|не шумите|программа работает|уведомление|какая погода|дай контакт|значение|джунгли зовут|жить хорошо|вот это да|минуточку|Джоконда|бумага|джинсовка|Яша и Костя|год назад|разговор|берёза|Венера|записка|мой вопрос|мальчик|чей дом|сделай потеплее|игрушка|чудесно|я говорю|ты знаешь|какая разница|передай привет|стоп""".split("|")


def main():
    directory = Path("samples")
    directory.mkdir(exist_ok=True)
    lib = espeakng_loader.load_library()
    base = str(Path(espeakng_loader.get_data_path()).parent)
    rate = lib.espeak_Initialize(2, 0, base.encode(), 0)
    if rate <= 0:
        raise ValueError("eSpeak initialization")
    chunks = []

    @c.CFUNCTYPE(c.c_int, c.POINTER(c.c_int16), c.c_int, c.c_void_p)
    def collect(samples, n, _):
        if samples and n:
            chunks.append(c.string_at(samples, 2*n))
        return 0

    lib.espeak_SetSynthCallback(collect)
    rng = random.Random(3912)
    for num, voice in enumerate(("f1", "m2", "f3", "m4", "f4", "m5", "f5", "m1", "f2", "m7")):
        if lib.espeak_SetVoiceByName(("ru+"+voice).encode()) != 0:
            raise ValueError(voice)
        unseen = num > 7
        case = f"synthetic{num}" if not unseen else "extra"+str(num)
        negatives = TEST if unseen else rng.sample(NEAR, 100) + rng.sample(EXTRA, 80)
        for label, phrases in (("pos", POS[:4]*6 if unseen else POS*6), ("neg", negatives)):
            for idx, phrase in enumerate(phrases):
                data = phrase.encode("utf-8")
                chunks.clear()
                lib.espeak_SetParameter(1, rng.randint(141, 212), 0)
                lib.espeak_SetParameter(3, rng.randint(31, 69), 0)
                if lib.espeak_Synth(data, len(data)+1, 0, 1, 0, 1, None, None) != 0:
                    raise ValueError(case)
                x = np.frombuffer(b"".join(chunks), dtype="<i2").astype("float32")
                audio = signal.resample_poly(x, 16000, rate)
                (directory / f"{case}-{label}-{idx:03}.s16").write_bytes(
                    np.clip(audio,-32767,32767).astype("<i2").tobytes())
        print(case, len(negatives), flush=True)


if __name__ == "__main__":
    main()
