# Двойная сверка чатов и GitHub для восстановления R4diag
**Дата аудита:** 13.12.2026 ~03:36 МСК. **Ограничения:** исторические фрагменты переписки, PDF-архивы пользователя, source-backed GitHub; это не полный экспорт всех чатов. Текущие `/dev/shm` и телефон не считать источниками самих исторических коммитов. Не копировать секреты или личные разговоры в репозиторий.

## Проверка спорного SHA коммита в обоих репозиториях
- Exact commit `9487c3aaed99b670834906ef5fa56297df266eff` через GitHub **найден** в публичном [jacob-mini2](https://github.com/indila334-lab/jacob-mini2/commit/9487c3aaed99b670834906ef5fa56297df266eff). Commit message `Do not report already installed without separately verifying controller pin`, затронутый файл: `r4diag/install_go_controller_pinned_from_termux.sh`, source blob SHA `9b7b19efa794c8915da83e6f5579ea4fc8ace804`.
- Тот же commit SHA **не существует** в private `indila334-lab/leon-evolution-lab` (GitHub REST response 422 `No commit found for SHA`); проверка по search для этого sha/path/старого Go `87ffd...` в private не нашла совпадений на default branch. Это **не означает**, что все старые упоминания отсутствуют в архивных/недоступных ветках.
- **В старой переписке** локальный телефонный файл называли `install_go_currentpin_20261211.sh`. Не следует предполагать, что это имя существовало как repo path. Подтверждённый GitHub файл имеет **другое имя**. Старый скрипт оперирует Go `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387` из release `v2-dialogue-connector-earlyrelease-20261211`, а **НЕ** финальным Go `87ffd...`. Причина и старая ошибка phone `remote_diag_integrity` описаны в доступной истории чата; не считать этот файл репродукцией успешного 09:26 UTC R4diag.

## Заново установлен точный источник успешного Go `87ffd8d...`
Поиск *истории GitHub-коммитов*, а не только имени файла, нашёл:
1. **Сборка-источник:** [commit `e997af913875e0a0721b6d01e9213b44cd3801f5`](https://github.com/indila334-lab/jacob-mini2/commit/e997af913875e0a0721b6d01e9213b44cd3801f5), GitHub Actions **run `48678302709` SUCCESS** `R4diagnostic first input numeric-only GO ARM build`, artifact `jacob-auto-connector-arm-r4-first-input-numeric`. SHA file expected: `87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a`.
2. **Публикация:** [commit `9abbfbcddc98f6f3cecca65bd9d98f1d23b45708`](https://github.com/indila334-lab/jacob-mini2/commit/9abbfbcddc98f6f3cecca65bd9d98f1d23b45708) added `.github/workflows/publish-r4-first-input-numeric-go.yml`; workflow **run `48678657530` SUCCESS**, job log explicitly содержит `R4_FIRSTINPUT_NUMERIC_GO_ARM_SHA_VERIFIED` и `R4_FIRSTINPUT_NUMERIC_GO_RELEASE_PUBLISHED`.
3. **Проверенный опубликованный release asset:** `https://github.com/indila334-lab/jacob-mini2/releases/download/v2-dialogue-connector-firstinput-numeric-20261211/jacob-auto-connector-arm`. Название asset и тег буквально присутствуют в verified publish workflow; содержимое при новом скачивании обязательно проверять по exact SHA, т. к. успех CI публикации сам по себе не доказывает текущие байты на телефоне.
4. **Физическая идентификация:** [docs/r4-followup-physical-raw-vqe-20261211.md](r4-followup-physical-raw-vqe-20261211.md) подтверждает Go `87ffd8d...` в эксперименте, а 11.12 09:26 UTC `TURNS_COMPLETED=2`, два PCM drain, подтвержденное восстановление.

## Что реально восстановлено на телефоне 13.12
- `G2_VERIFIED=jacob_stream_capture`, SHA `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c` — **владелица прислала итог Termux скачивания**, exact Rust first.
- `G2_VERIFIED=jacob_followup_capture`, SHA `76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6` — **владелица прислала итог Termux скачивания**, exact followup NoGate.
- Маркер `G2_RUST_ONLY_OK` получен, поэтому **2/3 конкретно подтверждённых основных R4diag ELF на телефоне**, не 2/полный комплект. К ним ещё нужны проверенный Go, playback, controller, guardian, bootstrap.
- Для Go подготовлен отдельный [recovery/acquire_verified_r4diag_go_to_phone.sh](../recovery/acquire_verified_r4diag_go_to_phone.sh) с проверкой exact SHA из опубликованного release, **только на телефон**, без SSH/запуска/deploy/override. **Не считать загруженным пока нет `G2_R4DIAG_GO_ONLY_OK`**.
- Общие R2/R3 PCM `937407...` и launcher `dbb5b5...` подтверждены в Termux. Старый R4 controller script private `experiments/alice-mini2/jacob-independent/v2-dialogue-trial-r4.sh` также pin PCM `937407...`; **но** это не отдельное доказательство exact successful R4diag controller/guardian содержимого после нескольких SHA-патчей.
- Не дёргать Termalin, прошивку, reset, Яндекс ID или штатные сервисы. `/data/opt` backup уже существует и захеширован; R4diag пока не устанавливать.

## Временная ловушка архивов
6-страничный PDF `Джейкоб — журнал 10–11 декабря 2026.pdf` заканчивается **в 12:14 МСК 11.12** и прямо говорит, что двухходового успеха на его момент ещё не было. 9-страничный PDF `Алиса и Джейкоб — журнал 12 октября–12 декабря 2026.pdf`, более поздний, включает **успех 12:26–12:29 МСК**. При конфликте выводов это разные временные срезы, а не противоречие. Факт успеха также независимо записан в публичном hardware log `docs/r4-followup-physical-raw-vqe-20261211.md`.

## Следующие шаги
1. Дождаться CI тестов phone-only SHA-пиннинга нового Go загрузчика. В Termux забрать точный Go `87ffd...` и подтвердить owner output, не трогая Mini2.
2. Зафиксировать точные PCM, guardian/controller и bootstrap SHA **как физический набор** и проверить артефакты в one-pass offline host pack с ABI и budget. Не заменять актуальный контроллер старым R4 или бездумно переписывать штатовские службы.
3. В план отдельной автономности включить проверенный постоянный launcher после normal start и after reboot **только после** успешного полного bundle, отката и наличия flash. Не путать восстановление 2-turn с обещанием 16-turn R5.
