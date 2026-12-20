"""Generate additional artificial variations (no cloned voices) with eSpeak NG."""
import ctypes as c
from pathlib import Path
import random

import espeakng_loader
import numpy as np
from scipy import signal
import json

# Additional synthetic stress set. No House training output is read here.
TEST = ("Погаси в коридоре", "Включи весь свет", "Выключи свет в комнате", "Алиса, который час?",
        "Какая завтра погода?", "Чей это кофе?", "Мне надо идти", "Принеси чай, пожалуйста",
        "Где мой кот?", "Всё хорошо", "Дай посмотреть", "Дай сюда", "Тут жарко", "Дай воды",
        "Эй, кто идёт?", "Выключи люстру", "Мне кажется", "Уже поздно", "Для кого?", "Что дальше?",
        "Открой окно", "Покажи мне", "Спасибо большое", "Вторая подсветка", "Всем привет")


def main():
    directory = Path("house3-stress")
    records = []
    noise = np.random.default_rng(2831)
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
    rng = random.Random(7353)
    for num, voice in enumerate(("m3", "m6", "f2", "m7")):
        if lib.espeak_SetVoiceByName(("ru+"+voice).encode()) != 0:
            raise ValueError(voice)
        case = f"test{num}"
        for label, phrases in (("pos", ("Джейкоб", "Джейкоб!", "Джейкоб?", "Джейкоб.") * 8), ("neg", TEST * 4)):
            for idx, phrase in enumerate(phrases):
                data = phrase.encode("utf-8")
                chunks.clear()
                lib.espeak_SetParameter(1, rng.randint(128, 222), 0)
                lib.espeak_SetParameter(3, rng.randint(28, 73), 0)
                if lib.espeak_Synth(data, len(data)+1, 0, 1, 0, 1, None, None) != 0:
                    raise ValueError(case)
                x = np.frombuffer(b"".join(chunks), dtype="<i2").astype("float32")
                audio = signal.resample_poly(x, 16000, rate)
                mode = "dry" if idx % 2 == 0 else "echo"
                if mode == "echo":
                    delays = np.r_[np.zeros(1251), .36, np.zeros(1051), .18]
                    audio = audio + signal.fftconvolve(audio, delays)[:len(audio)]
                    audio += noise.normal(size=len(audio)) * audio.std() * .1
                audio = np.pad(audio, (rng.randint(0, 17000), 16500))
                data = np.pad(audio, (0, -len(audio) % 960))
                name = f"{case}-{label}-{idx:03}.s16"
                (directory / name).write_bytes(np.clip(data,-32767,32767).astype("<i2").tobytes())
                records.append(dict(name=name, mode=mode, positive=label=="pos"))
    (directory / "reference.json").write_text(json.dumps(records))


if __name__ == "__main__":
    main()
