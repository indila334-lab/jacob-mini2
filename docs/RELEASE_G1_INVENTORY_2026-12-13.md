# G1 — инвентаризация поколений R2, R3, R4diag, R5
**Начато:** 13 декабря 2026, 03:15 МСК. **Рабочий источник:** публичный `indila334-lab/jacob-mini2`. **Режим:** ещё НЕТ утверждённого install/reboot-safe release. Ни одна запись ниже не уполномочивает запускать эти версии на Mini 2.

## G2.1 — начали сборку из exact публичных релизов (13.12.2026 ~03:30 МСК)
- Создан **отдельный локальный телефонный** загрузчик [../recovery/acquire_verified_r4diag_rust_to_phone.sh](../recovery/acquire_verified_r4diag_rust_to_phone.sh) с явным `--fetch-to-phone`: скачивает **только** SHA-pinned Rust first `b66d670...` и followup NoGate `76244322...` из двух исходных релизов в `$HOME/jacob-recovery-r4diag`. Старые R2/R3/R4 папки не трогает. По уже существующему файлу сначала сверяет SHA, не перезаписывает неверные. Временные `.partial` файлы удаляет при ошибке; в git/чат не отправляет ключи, config, audio и токены. Не подключается к колонке, `--live` отсутствует, скачанные файлы **не исполняются**.
- Добавлены [../tests/test_recovery_r4diag_acquire.py](../tests/test_recovery_r4diag_acquire.py) для offline синтаксиса shell, соответствия pins, отсутствия команды SSH и запрета небезопасной подмены. **GitHub write/read-back выполнен.** Не считать бинарники загруженными на телефон до получения `G2_RUST_ONLY_OK`; не считать полноценным релизом до exact Go `87ffd8d...`, player, controller, guardian, ABI и budget.
- Замечание: публичный `r4diag/install_go_earlyrelease_from_termux.sh` содержит Go `1cbebd6...`, **не** `87ffd8d...` успешного физического R4diag. Его URL нельзя бездумно включать. Следующим нужно добыть **exact 87ffd8d..** (возможно оригинал `$HOME/jacob-r4diag/install_go_r4baseline_20261211.sh` использует другие источники, но он пока не читался). Сначала подтвердить SHA с доказательством, потом включать в G2 bundle.

## G1.4 — полный owner-output targeted `find $HOME -maxdepth 5` (13.12.2026 ~03:27 МСК)
**READ-ONLY локальный Termux, пять разрешённых имён**, 11 найденных файлов (некоторые SHA повторяются); `G1_4_DONE`. Байты и SHA256 из вывода владельца:

| Путь от `$HOME` | Размер B | SHA256 | Значение |
|---|---:|---|---|
| `jacob-connector-test.hj5aTh/jacob-auto-connector-arm` | 6750370 | `3085cbc121e5d9e795b44925b1763fdac0113807bd9c98bf747a1c6b7a56d8db` | старый неизвестный коннектор |
| `jacob-ready/jacob-auto-connector-arm` | 6750370 | `3085cbc121e5d9e795b44925b1763fdac0113807bd9c98bf747a1c6b7a56d8db` | тот же ранний коннектор |
| `jacob-ready/jacob_stream_capture` | 636276 | `f966078636a3459143e05189532af5b2455f7eac36a6fe40cdb52295e04eb8e0` | ранний Rust, не R3 |
| `jacob-ready/pcm-output-armhf` | 872388 | `937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2` | общий PCM R2/R3 |
| `jacob-go-arm.q4Ht1w/jacob-auto-connector-arm` | 6750370 | `e10bac7ed1e8cda8fcf825ee2328e48fee628e3af87a8b154962ae30e63225d7` | старый неизвестный коннектор |
| `jacob-ready-v2/jacob-auto-connector-arm` | 7405728 | `f07d51348b265719fb8941c4c06e43b1a6e1161d0d939356824fd771e7bad5a3` | **R3 Go EXACT** |
| `jacob-ready-v2/jacob_stream_capture` | 675412 | `56eb3279d684bc96a8dab67cdbd59a45a18976bad3c27146c602c06f570439ad` | **R3/R2 Rust EXACT** |
| `jacob-ready-v2/pcm-output-armhf` | 872388 | `937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2` | **R3/R2 PCM EXACT** |
| `jacob-ready-v2/launch-one-turn-armhf` | 875272 | `dbb5b5be27ac9ffde7f0d114b80e63f11e419c6fd2b920aa2c299e2da11681f9` | **R3/R2 launch EXACT** |
| `jacob-ready-r4/jacob_followup_capture` | 669604 | `4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e` | **LEGACY R4** |
| `jacob-ready-r4/jacob-auto-connector-arm` | 7536800 | `22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5` | **LEGACY R4** |

**Строгий результат:** из SHA этих 11 файлов **не найдены** exact R2 Go `02eb090...`, exact physically successful R4diag Rust first `b66d670...`, followup `76244322...`, Go `87ffd8d...` или R5 Go (`59e9f83...`/`8e0cd25...`). Это ограниченный `find` по домашнему каталогу (глубина 5, пять имён, без архивов, без парсинга именованных по-разному файлов); отсутствие exact бинарника **не значит** отсутствия в релизе/Actions GitHub или в tar/ZIP. Каталог `jacob-r4diag` по отдельной проверке содержит телефонный runner и вспомогательные скрипты; правильная next action **НЕ новый широкий grep/find**.

**Переход к G2:** по проверенным исходным установщикам GitHub доступны pinned release-адреса двух успешных ARM Rust: `v2-firstmic-sixlanes-diag-20261211/jacob_stream_capture` sha `b66d670...`, `v2-followup-no-local-gate-20261211/jacob_followup_capture` sha `76244322...`. Старый `r4diag/install_go_earlyrelease_from_termux.sh` скачивал другой Go `1cbebd6...`, **НЕ успешный `87ffd8d...`**; его не смешивать. Для полного G2 всё ещё нужны точный Go artifact `87ffd8...`, player и controller/guardian SHA, и end-to-end host verify до записи в Mini2.

## G1.3 — R4 legacy + R4diag phone scripts (13.12.2026 ~03:26 МСК)
Владелица провела **локальный read-only** `find -maxdepth 3` по **ровно двум телефонным каталогам** `$HOME/jacob-r4diag` и `$HOME/jacob-ready-r4`, с allowlist имён файлов. Получено 6 совпадений (размер в байтах и SHA256; **первичный stdout в чате**):

| Каталог / файл | Байты | SHA256 | Интерпретация |
|---|---:|---|---|
| `jacob-r4diag/r4diag-phone.sh` | 10071 | `f3c4e4c757e4917a053089ffc35bc686d49b46f7eb464279a425d3cd0d2c8211` | телефонный R4diag runner, **наличие не доказывает полного ELF-комплекта** |
| `jacob-r4diag/install_go_r4baseline_20261211.sh` | 7577 | `f49b647d08cb8e1e0cf4b55a788e48a57eccd17f022b24c15110f6449569fc82` | вспомогательный установщик старого Go baseline; не исполнять без release gate |
| `jacob-r4diag/check_r4baseline_20261211.sh` | 3489 | `4602dedf216cbf54e0f60b4e92a13b259cf374bed2dda377036c3e33066b9f32` | вспомогательный checker baseline, не доказанный release |
| `jacob-ready-r4/jacob_followup_capture` | 669604 | `4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e` | **LEGACY R4 followup**, НЕ успешный R4diag NoGate `76244322...` |
| `jacob-ready-r4/jacob-auto-connector-arm` | 7536800 | `22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5` | **LEGACY R4 Go**, НЕ успешный R4diag `87ffd8d...` |
| `jacob-ready-r4/v2-dialogue-trial-r4.sh` | 9553 | `f12ff76dbfb6f56dd91af0800f0fab31bbea7c3fdeef0c7f3351b409a67a5588` | legacy R4 controller; не заменяет конечный R4diag controller |

**Шесть файлов найдены только среди allowlist в двух каталогах;** это не полная проверка всего Termux. Нет основания считать, что точные ELF R4diag отсутствуют в остальных телефонных папках / GitHub release. Важно: source `r4diag/install_followup_nogate_from_termux.sh` публичного GitHub ранее **скачивал** SHA-проверенный ARM ELF `76244322...` через GitHub Releases во временную папку, устанавливал через SSH в /dev/shm, затем очищал временную папку; телефонный архив мог его не содержать. Исходник/релиз надо проверить независимо, а НЕ искать в legacy R4.

**Следующая G1.4:** targeted read-only поиск только **имён** voice ELF и контроллеров в прочих телефонных `jacob-*` папках (без чтения секретов), затем hashes только для кандидатов. Одновременно изучить публичные R4diag source/release как альтернативный воспроизводимый источник exact binary. R2 отдельный Go не найден в проверенной `jacob-ready-v2`, остальные хранилища не проверены.

## G1.2 — Проверка на телефоне Termux (13.12.2026 ~03:25 МСК)
Владелица выполнила **локальный, без SSH**, цикл `sha256sum` в `$HOME/jacob-ready-v2`. Все четыре файла **FOUND и EXACT MATCH с R3-пинами** из `inventory/expected_binary_hashes.json`:
- `jacob_stream_capture`: `56eb3279d684bc96a8dab67cdbd59a45a18976bad3c27146c602c06f570439ad`;
- `jacob-auto-connector-arm`: `f07d51348b265719fb8941c4c06e43b1a6e1161d0d939356824fd771e7bad5a3`;
- `pcm-output-armhf`: `937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2`;
- `launch-one-turn-armhf`: `dbb5b5be27ac9ffde7f0d114b80e63f11e419c6fd2b920aa2c299e2da11681f9`.
- `$HOME/jacob-r4diag`: `PRESENT` как каталог, **без доказательства наличия его точных бинарников**.
- `$HOME/jacob-ready-r4`: `PRESENT` как каталог, **без доказательства наличия его точных бинарников**.
- Раздельный R2 Go SHA `02eb09...` в `$HOME/jacob-ready-v2` НЕ присутствует, так как по проверенному SHA его место занимает R3; в иных каталогах/архивах R2 ещё не искали. **R3 4/4 компонента SOURCE HASH VERIFIED на телефоне**, не означает что она уже автономно функционирует на колонке.
**Следующий этап G1.3:** read-only `find` с отбором названий исполняемых файлов/скриптов в **двух известных телефонных каталогах R4**, отсортировать и сверить SHA с реестром. Не показывать файлы client.json, key, token, env или все произвольные скрипты с потенциальными паролями; не выполнять live-запуск.

## G1.1 — ФИЗИЧЕСКАЯ ИНВЕНТАРИЗАЦИЯ 13.12.2026 ~03:21 МСК (проверено)
Владелица выполнила ранее подготовленную READ-ONLY команду по рекурсивному `find` в **двух ограниченных постоянных каталогах**: `/data/opt/leon-native-voice-stage` и `/data/opt/bin`. Вывод показал **ровно четыре исполняемых файла >=100000 байт**, без учёта файлов меньшего размера, файлов без execute-bit, исключённых расширений и остальных директорий:

| Путь | Байты | SHA256 | Статус относительно R2/R3/R4diag/R5 |
|---|---:|---|---|
| `leon-native-voice-stage/leon-quasar-voiceid-audit-armv7` | 27328672 | `dddd3ab732444be8b4b08151838b49096230f7a51a57c8f225421dba0b460aec` | **Legacy VoiceId**, исторический known-old audit (private `HANDOFF_2026-12-05_LIVE_BRIDGE.md`); не доказанный R2–R5 |
| `leon-native-voice-stage/leon-quasar-voiceid-armv7` | 27328672 | `b92a1a6f31a91d971a6843fd6c58fda427f3ea4addbe4d8ca86888c9406bca02` | **Legacy VoiceId**, не pin R2–R5 |
| `bin/dropbear` | 2787720 | `374be9f85dabfab4d1f649d553f45e6238973e272b447fd2d81c2ab24a654db2` | SSH, не голосовой R2–R5 |
| `bin/dropbearkey` | 2370048 | `86dee7ca66376f9ff463dd3d455e8f248239becdeb46ea8f71886ef1eaa4d3e7` | SSH, не голосовой R2–R5 |

**Интерпретация строго по охвату:** среди четырёх файлов **нет совпадений** со SHA-пинами 4 поколений из `inventory/expected_binary_hashes.json`. Это НЕ доказывает отсутствия R2–R5 во всём хранилище, в неисполняемых/маленьких файлах, в иных директориях, на телефоне или в GitHub. Не удалять две 27 MB VoiceId программы только потому, что они «старые»: раньше подтвердили их хеши, работающие старые voice маршруты, и есть hardlink/mount/storage риски.

**Простое различение поколений для следующих чатов:**
- **R2:** один физический turn (один wake/вопрос и один слышимый ответ), trial `--one-live-turn`.
- **R3:** тоже один turn с адаптивным input-end/fallback и штатным restore; второе физическое испытание другого поколения **не** означает второй вопрос в одной сессии. Прямое свидетельство private `docs/HANDOFF_2026-12-10_R2_R3_R4_R5_MEMORY.md`, отдельный R3 `--one-live-turn`.
- **R4/R4diag:** two-turn without second wake word, успешная физическая R4diag 11.12 09:26 UTC (`TURNS_COMPLETED=2`).
- **R5:** рассчитана до 16 ходов в сессии, первоначальная цель приёмки три подряд, EOF не решён.

**Следующая G1.2:** повторно сверить состояние целевых бинарников на телефоне (R2 vs R3) и вложенных каталогов R4diag без выполнения и без показа чувствительной конфигурации; при наличии доказательства добавить их SHA и размеры. **Не запускать live испытания** и не заносить R4diag в persistent directory, пока состав release не полон.

## Цель
Рабочие компоненты Джейкоба должны исполняться **самой Mini 2 без подключённого телефона/ПК/Termalin** после нормального старта и, позднее, после штатного reboot. Резервные варианты на телефоне НЕ означают, что для обычного разговора понадобится телефон.

## Уже подтверждённые факты
- 13.12 ~03:02 МСК: резервная копия `/data/opt` через direct SSH в локальный защищённый Termux TAR: `BACKUP_OK`, `tar -tf` success, mode 0600, 80M, SHA256 recorded at [CURRENT_STATE.md](CURRENT_STATE.md). TAR не размещать в GitHub, не пересылать в чат, может содержать секреты. Не содержит `/dev/shm`.
- Read-only Mini2: `/data/opt/leon-native-voice-stage` **53728 KiB**, `/data/opt/leon-native-voice-backup` **68 KiB**, `/data/opt/bin` **5044 KiB**, `/data/opt/leon-openssh-isolated` **15680 KiB**, `/data/opt/leon-termalin-agent` **7196 KiB**. `df -k`: **25664 KiB available** на соответствующем разделе. Эти цифры **не доказательство наличия рабочего R2/R3/R4diag** в каталогах.
- После reboot `/dev/shm` очищена, испытательные `jacob-frontend.*` отсутствуют. Системная firmware 46 и root SSH сохранились.
- На Termux `R2_PHONE_SCRIPT=PRESENT`, `R3_PHONE_SCRIPT=PRESENT`; `$HOME/jacob-ready-v2/jacob-auto-connector-arm` физически проверен SHA на **R3**; отдельный R2 ELF не подтверждён. Старый телефонный каталог `$HOME/jacob-archive-20261210` существует, **53M**, но содержит исторические ELF от 05.12, не доказанный набор R4diag.
- 11.12 ~12:26 МСК: физическая R4diag два хода с `TURNS_COMPLETED=2` и `RESTORE=confirmed`. Точный состав всеобъемлющего релиза для последнего успешного теста **ещё не установлен**.
- R5: разные ARM Go `early` и `ready`, R5 EOF после listen.stop до STT, не заменяет R4diag.

## Строгая таблица pin SHA

Однозначный машинный реестр: [../inventory/expected_binary_hashes.json](../inventory/expected_binary_hashes.json) и 5 автоматических тестов [../tests/test_expected_binary_hashes.py](../tests/test_expected_binary_hashes.py).

**R2 (один ход):** Rust first capture `56eb3279d684bc96a8dab67cdbd59a45a18976bad3c27146c602c06f570439ad`; Go connector `02eb090b5f6997e7ed850fd284274cc153a7456e55856305dca4ecde2a0558f6`; player `937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2`; launcher `dbb5b5be27ac9ffde7f0d114b80e63f11e419c6fd2b920aa2c299e2da11681f9`. Источник: **прямое чтение** private `experiments/alice-mini2/jacob-independent/run-v2-explicit-stop-r2-from-termux.sh` на текущей default branch.

**R3 (один ход):** те же Rust first capture, player и launcher, но Go connector `f07d51348b265719fb8941c4c06e43b1a6e1161d0d939356824fd771e7bad5a3`. Источник: private `.../run-v2-explicit-stop-r3-from-termux.sh`. **Важное исключение:** они используют одно и то же имя `jacob-auto-connector-arm` в телефонной папке. Физическое наличие R3 не означает наличие R2; для будущего release pin нужна независимая версионированная раскладка, и shared ELF только через SHA-проверку.

**R4diag (физически 2 хода):** first Rust `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c`; followup Rust **без локального amplitude gate** `76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6`; Go ARM `87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a`. Источник: `docs/r4-followup-physical-raw-vqe-20261211.md`, `docs/TURQUOISE_BOUNDARIES.md`. **ПРОБЕЛ:** отсутствуют точно подтверждённые и физически доступные успех-time player/controller/guardian/phone-runner hashes для полного release manifest. Нельзя угадывать их по старому R4.

**R5 (нестабильна):** early Go `59e9f83fcc77cafbe08aa34aa2709fe148e24a22812f621f375e668d7f2814dd`; later `ready` Go `8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716`. `r5/README.md`, `r5/binaries/20261211-ready/manifest.json`. Две сборки взаимозаменяемыми **не считать**, три последовательных реальных ответа не достигнуты.

## Непосредственный следующий G1 замер (один, READ ONLY)

Надо реально узнать, какие большие исполняемые файлы стоят в **постоянной** памяти Mini2 `/data/opt/leon-native-voice-stage` и `/data/opt/bin`, их размер и SHA256, чтобы сравнить с реестром выше. Вывод только путей и SHA исполняемых файлов; ни config, ни ключи, ни журналы не читаются и не печатаются. Для экономии вывода выводить только файлы >100 KiB без расширений секретных/конфигурационных файлов. Не запускать сами программы, не добавлять стороннего ПО на Mini2. В чат прислать только обезличенные `INVENTORY_* ` строки. Если `sha256sum` недоступен или у владельца SSH error, не предпринимать записи на устройство.

После реального замера:
1. Сверить каждую SHA с `inventory/expected_binary_hashes.json`, отделить MATCH / LEGACY / UNKNOWN. Одно имя ≠ один файл по содержимому.
2. Независимо посмотреть на телефоне R2/R3 `jacob-ready-v2`, отдельные `r4diag` артефакты, release downloads, а затем R5; ничего не удалять.
3. По фактически имеющимся ELF считать минимальные уникальные bytes + safety reserve на UBI, не ориентироваться на сумма `du` как на размер освобождаемого места.
4. На хосте собрать release manifest SHA/size/ABI, пройти offline integrity gate `tools/verify_release_bundle.py`; до этого НЕТ device writes.
5. Только после полной независимой проверки, места и recovery plan выбрать один runtime основной + отдельно возможность возврата к R3, без обязательного телефона. Автозапуск после reboot — отдельный испытанный этап, не часть G1.

## Не путать
- **Не путать** debug VoiceId stage размером 53 MiB с установленными R2–R5; по имени папки версия не определяется.
- **Не путать** исторический услышанный ответ, существующий бинарник и принятый автономный релиз.
- **Не путать** запас свободного места на телефоне с запасом flash Mini2.
- **Не путать** резервную R3 на телефоне с потребностью в постоянно включённом телефоне.
- **Не менять** штатные сервисы, OTA, SSH, Termalin, runtime файловую систему до завершения измерений.
