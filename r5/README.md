# R5: многоходовый Джейкоб, изолированное продолжение успешной R4diag

**11 декабря 2026 года.** Статус: **код и ARM-исполняемый файл собраны; на колонке R5 ещё НЕ установлен и НЕ подтверждён живым трёхходовым тестом.** R4diag уже физически завершила два вопроса с восстановлением Алисы.

## 0. Не путаем версию с результатом

| Стадия | Что уже доказано | Чего НЕ доказано |
|---|---|---|
| R4diag, 11.12 09:26 UTC | Два успешных STT/TTS хода, оба воспроизведения завершены, штатная Алиса восстановлена | Точное содержание распознанной второй фразы в текстовом логе отсутствует |
| R5 Go/ARM | Отдельный Go ARMv7 ELF, перенесённый с **точного успешного** R4diag source, тесты, 1..16 ходов, единственный `leonXOpenSession` call site, исходные ACK/drain сохранены | Реальные 3+ ответа на Mini 2 |
| R5 policy offline | Абсолютный 30-секундный дедлайн от подтверждённого PCM drain, отдельный 45s wake и максимальные 16 ходов, неверные 17/100 блокируются как ошибки конфигурации | Этот модуль пока НЕ подключён к физическому Rust/Go потоку |
| R5 live `--three-live-turns` | Исходники отдельного контроллера, настоящего auto-restoring guardian, stage-only инсталлятора и phone runner созданы, host-проверки | Потребуется отдельный реальный запуск владельца; Termalin-доступ к root Mini2 отказал |

## 1. Источник именно рабочей R4diag

`r5/auto-connector-r4diag.go` Git blob `825ad137e1c15ca51f0cdfd2d52716ed566fee87`, из commit `e997af913875e0a0721b6d01e9213b44cd3801f5`. **Не** более поздний Go, который измерял Opus-пакеты.

`connector/device-dialogue.go` baseline Git blob `1cac5541ce62a7b6af7ca432a0d19d492ebdb652` неизменен. `r5/device-dialogue-r5.go` является отдельной реализацией; `r5/prepare-r5-source.py` меняет entrypoint **только внутри временной CI папки**. R4 исходники не перезаписываются.

**R5 ARM Go release:** [v2-dialogue-connector-r5-multiturn-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-dialogue-connector-r5-multiturn-20261211), бинарный SHA256 `59e9f83fcc77cafbe08aa34aa2709fe148e24a22812f621f375e668d7f2814dd`. [GitHub Actions build 48757150695](https://github.com/indila334-lab/jacob-mini2/actions/runs/48757150695): PASS + ARM32 static binary + старые работающие и новые тесты.

Остальные три бинарника копируются **только в новую** `$stage/v2-binaries-r5` из физически проверенной `$stage/v2-binaries-r4diag`:
- first Rust: `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c`
- no-local-gate followup Rust: `76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6`
- ALSA playback: exact SHA сверяется с **реальным R4diag бинарником** на колонке, не угадывается из старого R4.

## 2. Изоляция файлов и процессов

- `$stage/v2-dialogue-trial-r5.sh` запускает **свою** ветку `detached`, не старую R4 (ранее именно это сломалось в R4diag).
- `$stage/v2-guardian-signal-r5.sh` скопирован по логике с актуального `r4diag/guardian-auto-restore.sh` и может независимо восстановить сток после пропажи контроллера; разрешено воздействие на **собственный** launcher PID с проверенным start tick.
- `$stage/v2-dialogue-trial-r5/` собственный журнал, креденциалы только временно в `0600`, без записи в Git.
- `$stage/v2-binaries-r5/` только R5 копии и новый Go. R2/R3/R4/R4diag не трогаем.
- R5 guardian бюджет для 3 ходов больше старого R4 310 s, для 16 рассчитывается отдельно. Старый двухходовый shell-предел 170 s не копируется.
- `r5/stage-r5-from-termux.sh` **только установка**; `r5/run-r5-from-termux.sh` **отдельный явно запускаемый** тест трёх ходов.

## 3. 🩵 Бирюзовая проверка новых решений

| Решение | Что защищаем | Число / источник | HARD или SOFT | Ожидаемые данные при ошибке |
|---|---|---|---|---|
| `maxTurns=16` | Конечное количество ходов и расчёт бюджета | Наш предел, **не** предел XiaoZhi | 🩵 SOFT | `R5_SOFT_MAX_TURNS_INVALID actual=N expected=1..16` |
| `45s` первое wake | Бесконечное ожидание до первого вопроса | Сохранённое значение рабочего R4 | 🩵 SOFT | `first PCM block: deadline exceeded`, не «GitHub блокировал» |
| `30s` начать следующий вопрос | UX ожидание после настоящего drain | Спецификация R5, положительный fake-clock тест | 🩵 SOFT, **физически пока не подключён** | Нельзя считать `JACOB_FOLLOWUP_LISTENING_READY` событием speech onset |
| `16×32мс` прогрев followup | Отбросить стартовые кадры VQE | Из текущего работающего no-gate R4diag | 🩵 SOFT | `JACOB_FOLLOWUP_READY_AFTER_MS` |
| **НЕТ** местного порога амплитуды | Не терять тихую речь | В R4 `actual_peak=99` при `required=270` | Ранее 🩵 SOFT, снят | `JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE` |
| source release ACK, аппаратный mute, фактический ALSA drain, восстановление стока | Реальный ресурс, физически работавшая Алиса | Из успешной R4diag | **HARD** | Конкретная метка ошибочного ACK / drain / stock |
| Тайм-аут контроллера `125×turns+80s`, guardian `125×turns+170s` | Конечная нагрузка в ограниченном эксперименте | Наши допуски, **не** серверный закон | 🩵 SOFT | `R5_SOFT_CONVERSATION_DEADLINE_actual_X_expected_Y` |

## 4. Что реально делает первоначальная R5-3 ARM

Подтверждённое R4 поведение расширено до **трёх или более последовательных turns в одном WebSocket**, без возврата второго локального порога громкости. После каждого ответа физический playback drain, новый wake-free Rust-источник, 16 кадров READY; текущий Go manual вход работает в 7.2s bounded окне.

**Честная граница:** существующая no-gate запись начинает передавать звук сразу после READY. Следовательно, отдельный настоящий **30-секундный idle до speech onset ещё не реализован** в живом адаптере. `r5/policy/policy.go` реализует правильную модель и проверяет её, но её нельзя просто подключить к потоку, который не сообщает надёжный onset; это снова породило бы фиктивную границу. Порог `270` или 3-frame streak **не возвращать**.

## 5. Исправление от 11.12: диагностика не может отменять успешный Go

**Найденные дефекты и конкретные правки:**

- Старый `stage-r5-from-termux.sh` скачивал controller из `f3ad73e...`, но требовал blob `70dfa770...` другого, уже исправленного файла. До SSH получался собственный `controller_source_mismatch`. Пин заменён на **реально совпадающие** commit `09d28242cffd006f961b3ebb40cd85c17851a151`, blob `977116e92734fbefc01c5ee5d741a51ba0ff5823`. Проверку целостности **не отключали**.
- Старый controller после `Go exit=0` вызывал `die R5_HARD_MISSING_COMPLETED_TURNS` при отсутствии строки `JACOB_DIALOGUE_TURNS_COMPLETED=N` в журнале. Теперь `report_completed_turns` **только сообщает** `JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed`, `not_reached` либо `pass`. Отсутствие лога и ошибка `sed` сами по себе не делают успешный Go неуспешным.
- **Исходные ошибки сохранены:** при `Go exit=7` получаем `JACOB_CONVERSATION_ERROR=R5_GO_EXIT_NONZERO_actual_7`; `JACOB_V2_RESTORE=NOT_CONFIRMED` остаётся отдельной реальной ошибкой, а `RESTORE=confirmed` отдельно виден даже при пропавшем логе.

**Реальные стендовые подтверждения:** [24 host-теста контроллера и диагностики](https://github.com/indila334-lab/jacob-mini2/actions/runs/48762500574) и [15 тестов установщика с реальным HTTP-скачиванием именно закреплённых controller, guardian и ELF](https://github.com/indila334-lab/jacob-mini2/actions/runs/48762576721). Все прошли, **Mini2 не меняли**. Подробное правило внесено в [🩵 Бирюзовый реестр](../docs/TURQUOISE_BOUNDARIES.md).

**Актуальная установка только stage-only** (не использовать предыдущую ссылку на старый installer):

```bash
f="$HOME/jacob-r5-stage.sh"
curl -fLsS --retry 2 --max-time 60 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/dfe5f367a81527911a01f4045752bdcca718486b/r5/stage-r5-from-termux.sh" -o "$f"
test "$(git hash-object "$f")" = "258ae8aca094936941ab8438252cfc30069e3e7e"
bash -n "$f" && bash "$f" --stage-only
```

Эта команда готовит файлы R5 **без запуска голоса**, после неё необходимо отдельно подтвердить установку по выводу Termux, не объявлять успех заранее.

## 6. Порядок приёмки

1. **Только чтение / сравнение**: актуальный baseline R4diag и stock `--verify`, точные SHA трёх уже доказанных ELF и независимый SHA плеера.
2. Stage-only нового R5. Результат `R5_STAGE_READY_SEPARATE_LIVE=yes` + `R5_STAGE_NO_VOICE_RUN=yes`. Ничего ещё не звучит.
3. Только по отдельному действию владельца `--three-live-turns`; вопросы 2 и 3 приглашать **после** своего `JACOB_FOLLOWUP_LISTENING_READY`, не по старому READY первого хода.
4. Подтверждение **трёх** физических ответов требует маркера `JACOB_DIALOGUE_TURNS_COMPLETED=3` и услышанных владельцем ответов. Но отсутствие маркера **не делает уже успешный Go неуспешным**: это `JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed`. Отдельно проверяются `Go exit` и `JACOB_V2_RESTORE=confirmed`; текстовый marker не доказывает правильность распознавания без прослушивания человеком.
5. Отдельная задача R5-idle: проверить onset при тихой речи и ровно 30s после настоящего ALSA drain, а затем 16-ходовую физическую сессию. Изменять только один компонент за раз.

**Статус на сегодня: PASS означает CI, не физический R5.** Если при staging обнаружится несоответствие источника, выводить `actual/expected`, выяснять причину; не обвинять GitHub/Termux/OpenAI, когда отказал наш собственный `if`.
