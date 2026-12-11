# R5: 11 декабря 2026, около 16:15 МСК — один успешный ход, второй EOF до STT

**Источник:** журнал Termux от владельца, переданный в текущем чате. Это подтверждённый физический опыт R5 на красной Mini 2, а не стендовый тест. Не заменяет и не отменяет физически успешную двухходовую R4diag.

## Наблюдение

- Запуск старого сохранённого phone runner (Git blob `30b2ca2bc4093f57f9b5f61ae81954d3b1af7432`) после архивирования предыдущего завершённого опыта: `R5_PREVIOUS_TRIAL_ARCHIVED`, `R5_PHONE_SEPARATE_BINARY_PINS_VERIFIED=yes`, `JACOB_V2_CONTROLLER=detached`.
- **Первый ход успешен, ответ слышала владелица.** Лог: `JACOB_DIALOGUE_STT_MS=7722`, `TTS_START_MS=7737`, `TURN_PLAYBACK_DRAINED=1`, `JACOB_R5_ALSA_DRAIN_CONFIRMED_TURN=1`; `REPLY_PCM_MS=9120`. Первый вход: `INPUT_NUMERIC_FRAMES=120`, `MEAN=4`, `PEAK=36`, `NONZERO=38`. `INPUT_END_FALLBACK` (~7,2 с), `INPUT_STOP_SENT`, release ACK 16 мс. Это одновременно подтверждает, что столь слабые агрегаты **в определённом опыте** способны дать STT/TTS.
- **Второй ход действительно начат:** `JACOB_DIALOGUE_TURN=2`, `JACOB_FOLLOWUP_ARMED`, `JACOB_FOLLOWUP_LISTENING_READY`, `READY_AFTER_MS=533`, `JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE`, phone `ready-turn-2=yes`. Нет локального порога 270. Второй ввод: `INPUT_NUMERIC_FRAMES=120`, `MEAN=0`, `PEAK=1`, `NONZERO=2`, `ABOVE50=0`, `VOICED=0`; `INPUT_END_FALLBACK`, `INPUT_STOP_SENT`, release ACK 22 мс.
- **Второго STT/TTS нет**: `JACOB_DIALOGUE_BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1`, `failed to read frame header: EOF`, `JACOB_V2_LAUNCHER_EXIT=1`. К третьему ходу не переходили (`ready-turn-3=no`). Phone runner напечатал `R5_THIRD_MIC_NOT_READY`, хотя фактическая ошибка была во втором ходе.
- **Восстановление штатной Алисы подтверждено:** `exit=yes`, `restored=yes`, `R5_EXIT=1`, `JACOB_V2_Q_START_EXIT=0`, `JACOB_V2_RESTORE=stock_processes_and_config_verified`.

## Что является фактом, что не доказано

1. Неудача второго хода **не является отсутствием READY** и **не является восстановленным порогом 270**: в журнале присутствуют READY и NO_LOCAL_VOLUME_GATE.
2. Go получил почти нулевой **обработанный PCM** второго хода. Это не доказывает тишину окружающей среды или отсутствие речи пользователя: показатель снят после микрофонного тракта/обработки, до Opus. Причина ослабления не установлена.
3. EOF без кода закрытия (`-1`) сам по себе **не называет причину на стороне XiaoZhi**. Такое закрытие уже наблюдалось в R4diag; оно может сопровождать, но не доказывает, отклонение тишины сервером.
4. `INPUT_END_FALLBACK` возник на обоих ходах. Первый успешно распознан, поэтому один лишь fallback **не достаточен** для объяснения неудачи второго.

## Следующая минимальная проверка

**Только чтение уже сохранённого `controller.log` R5**: сравнить `JACOB_FOLLOWUP_RAW_*`, `JACOB_FOLLOWUP_ALSA_CH*_*` и `JACOB_FOLLOWUP_*VQE*` (цифровые агрегаты), особенно после READY, с пост-обработанными `INPUT_NUMERIC_*` и первой репликой. Проверить, есть ли ненулевая речь **до VQE** и уменьшается ли она после обработки. Не записывать PCM, транскрипты или секреты. Если RAW и ALSA тоже почти нулевые, исследовать иной участок, не объявлять VQE причиной заранее.

В старом phone runner причина провала маскируется как `R5_THIRD_MIC_NOT_READY`. Исправленный phone runner в GitHub (готовый код/CI, но на телефоне владельца ещё не заменён) отображает реальный `exit`, восстановление и diagnostic lines при `ENDED`. **Это отдельный OBSERVE-патч, не исправление аудиотракта.**

🩵 Новых SOFT-ограничений/порогов не вводить. R4diag, бинарники и stock не менять при анализе.
