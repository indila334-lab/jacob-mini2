# R4diag first-turn input queue full after manual stop (2026-12-10 23:08 UTC)

Public technical checkpoint. No secrets, audio samples, household network addresses or personal speech content.

## Actual Mini 2 incident

Owner ran the already staged **raw-vs-VQE diagnostic** R4diag in a separate live trial. The trial **did not reach the second turn**, so raw/VQE follow-up metrics were not produced.

Trace ordering (hardware, from owner Termux):

- `JACOB_DIALOGUE_TURN=1`; `JACOB_STREAM_ARMED`; `JACOB_STREAM_WAKE`; `JACOB_DIALOGUE_HELLO_MS=2903`
- `JACOB_DIALOGUE_INPUT_END_FALLBACK`; `JACOB_DIALOGUE_INPUT_STOP_SENT`
- `JACOB_STREAM_ERROR=stream queue full`
- `JACOB_AUTO_CONNECTOR_ERROR: failed to get reader: failed to read frame header: EOF`
- `JACOB_V2_LAUNCHER_EXIT=1`; `JACOB_CONVERSATION_ERROR=launcher_failed`
- `JACOB_V2_RESTORE=stock_processes_and_config_verified`; `JACOB_V2_RESTORE=confirmed`

There was **no successful first TTS** in this run. The phone's `R4DIAG_FOLLOWUP_NOT_READY` follows from no completed first playback and is not evidence that the new raw-VQE follower failed. The previously proven first audible turn is still historic evidence but not this run's result.

## Source cause, separated from observed symptom

Read the actual existing first source (previously private source file `jacob_stream_capture.rs`, SHA blob `dbded244e8574c4a33c89182af517d8a10f343c6`): `QUEUE=256` normal 512-sample frames, about **8.192 seconds** of bounded local audio. `submit` uses non-blocking `try_send`; when sender cannot drain, `stream queue full` aborts source and does **not** produce its release receipt. This is correct safety behaviour.

The current publicly maintained Go `connector/auto-connector.go` takes up to `autoAckInputMax=120` 60-ms packets (**7.2s**) before its local no-speech fallback sends `listen.stop`. **Before the fix** `autoTurnWithAcknowledgedIO` invoked `release` ONLY on cloud `tts.start`, not on the already sent `listen.stop`. A delayed cloud response leaves the first Rust source still feeding data after Go has finished reading, making a full queue likely. The actual source ordering and hardware trace align. Other server/network delays are not excluded.

## Candidate mitigation, source and offline tests ONLY

Changed **public Go source** `connector/auto-connector.go`:

1. After successful explicit `listen.stop`, non-blocking signal `inputStopped` to turn event loop.
2. On input-stop receipt, call existing explicit source-release callback, with hardware source stop and ACK as before. This occurs **even if server STT/TTS is delayed**, without closing or reopening the XiaoZhi websocket.
3. On `tts.start`, retain the prior source-release path if cloud replied sooner than local stop; `sync.Once` ensures only one release/ACK per turn. PCM reply playback remains dependent on source release and validated output drain.
4. If release/receipt fails, return original error and **do not** proceed to output.
5. The existing physical mic switch, Go turn budget, Rust stop and restore guards are unchanged. The change is **not deployed** to Mini 2; already staged follow-up raw/VQE capture ELF is also unchanged.

Two new mock-backend tests in `connector/auto-connector_test.go`: delayed TTS blocked until source release after manual stop, and failure of release receipt suppresses output.

**Verification gate:** public workflow `Build Jacob V2 connector with explicit listen stop` must test these two cases, old acknowledged source and R4 regression cases, then cross-compile ARMv7. No physical stage/test until GitHub test and pinned SHA and rollback installer are verified. No `--live` repetition of currently installed binary because it has not changed.

## Proven Go repair / device stage contract (2026-12-10 23:20 UTC)

**Go connector fixed, tested and built:** CI [48670542269](https://github.com/indila334-lab/jacob-mini2/actions/runs/48670542269) SUCCESS. Exact public source commit `6d937a3b867f10f6a6bdde7f773aeb9428abf277`. New Go ARMv7 ELF (statically linked) sha256 `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`, published prerelease [v2-dialogue-connector-earlyrelease-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-dialogue-connector-earlyrelease-20261211). New mock-server regression **requires immediate mic source release on local listen.stop even with TTS blocked until the source release** and passed. Missing release ACK fails closed without audio playback and passed. Existing two-turn and first-reply/playback tests passed.

**No physical deployment yet.** The current Go source uses explicit `inputStopped` event (non-blocking after write of manual `listen.stop`) processed on the main turn event loop. `sync.Once` ensures only one source-release ACK on earlier `input_end` or later `tts.start`. `autoTurnWithSeparatePlayerStart` strictly delays ALSA player creation until real server `tts.start`; existing Go callers retain the original API. Existing websocket remains open across turns. No Rust or firmware edits in this fix.

**Stage-only installer in public GitHub** `r4diag/install_go_earlyrelease_from_termux.sh`, exact commit `828e3d8b19baad8618508ab1a689677e9c9deedd`, Git blob `cca42ddb059a5bf45e4b168ed8401c7c28f4a306` (verify the current exact hash after CI). It downloads the pinned new Go release SHA and pinned controller patcher; requires the exact old R4diag Go sha `22f826af...`, prior failed trial recorded `JACOB_STREAM_ERROR=stream queue full` and `JACOB_CONVERSATION_ERROR=launcher_failed`, real `RESTORE=stock_processes_and_config_verified`, intact original R4 Go, and still-staged raw-versus-VQE followup ELF sha `d31f1bc...`. Backups old Go and controller; only updates R4diag Go and its controller sha pin; does not touch phone runner, legacy R3/R4, rawdiag ELF, PCM player, firmware or stock service; archives previous failed one-turn trial. Restores original trial as well as controller+Go if remote commit/archive fails. **No voice execution by install script.** CI 11 host-only tests must show green before user runs it.

**Required next physical step:** one verified Termux download + Git blob + `bash -n` + `--stage-only` only. If stage successful, a *separate* `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live` owner-initiated test can address first turn and collect raw/VQE second-turn levels. Do NOT repeat older --live now.

## Owner-requested R2/R3/R4 baseline installer (2026-12-10 23:30 UTC)

After previous Go stage returned `R4DIAG_GOEARLY_ERROR=remote_preflight_not_safe` without changes, owner explicitly requested retaining **only the R2/R3/R4 level of safety checks** instead of new brittle preconditions. No claim has been made about which individual old check failed.

New separate `r4diag/install_go_r4baseline_from_termux.sh`, exact source commit `d6a42844fc7e5fb172770f12bd3ba90d5cd7c6a1`, Git blob `f1e78bd17d8305712f6d7cdc01565219cc2d539c`. New patcher `r4diag/patch_go_r4baseline_digest.py` commit `e064439f27337f58f286f3a856f676b4db40d40a`, blob `8c0537b7d9d0c766dd2ab6f4a09ddd746eea4993`. The stage requires only the stock process checks, existing controller/guardian syntax, SHA-pinned installed Go + raw diagnostic and untouched original R4 Go, the prior trial's `restored` marker, absence of an active `client.json`, and non-clobbering backup/atomic-swap/rollback paths. **Removed** exact past failure-string greps, controller-log content check, `guardian-finished`/exit markers, and fragile phone prompt text check. Controller patch updates exactly one Go SHA and leaves R4/R2/R3 safety implementation intact. No firmware or user/device secrets modified, no `--live` invoked.

Host-only CI [48673227325](https://github.com/indila334-lab/jacob-mini2/actions/runs/48673227325) **SUCCESS, 12/12** tests. **Physical installation not yet rerun**. The previously staged `raw-vs-VQE` follower remains intact; stock Alice is restored. The original overly strict installer should NOT be re-run.

## Physical test after actual Go + phone SHA alignment (2026-12-11 00:00 UTC)

Owner's R4diag Termux `--live` after Go installed (`1cbebd6c...`) and phone remote SHA aligned. **Failure shifted**, proving early release fix works:

```text
JACOB_DIALOGUE_TURN=1
JACOB_STREAM_ARMED
JACOB_STREAM_WAKE
JACOB_DIALOGUE_HELLO_MS=2475
JACOB_DIALOGUE_INPUT_END_FALLBACK
JACOB_DIALOGUE_INPUT_STOP_SENT
JACOB_DIALOGUE_SOURCE_RELEASE_TRIGGER_INPUT_END
JACOB_DIALOGUE_SOURCE_RELEASE_BEGIN
JACOB_STREAM_SAMPLES=160592
JACOB_DIALOGUE_SOURCE_RELEASE_DURATION_MS=13
JACOB_DIALOGUE_SOURCE_RELEASE_ACK
JACOB_AUTO_CONNECTOR_ERROR: failed to get reader: failed to read frame header: EOF
JACOB_V2_LAUNCHER_EXIT=1
JACOB_V2_RESTORE=stock_processes_and_config_verified
JACOB_V2_RESTORE=confirmed
```

**Facts:** no `stream queue full`, source release/ACK successful, no server `STT` or `tts.start` marker before the WebSocket EOF; the first reply did **not** play; not a second-turn probe failure. The owner's separate read-only SSH inspection found `exit=present`, `restored=present` and running stock processes. R2/R3/R4 protections and stock restoration continue working.

**Interpretation vs unknown:** `INPUT_END_FALLBACK` comes from Go `autoAckSpeechEnd`: after 120×60ms PCM packets, it saw fewer than 6 frames with mean abs amplitude >=450. This is a threshold-derived fact, not proof no audible speech was transmitted; a previous successful first reply also had `INPUT_END_FALLBACK`. Server WebSocket closed without a clean reply; root cause is not yet distinguished between inaudible post-VQE speech, ASR/protocol failure, backend close and network abort. Public upstream XiaoZhi v2.0.4 supports `listen.stop` in manual mode; the separate open xinnan-tech server implementation only starts nonstream ASR on stop if its buffered audio is nonempty, but actual user's cloud provider's server implementation has **not** been established.

**Separate diagnostic candidate only, not physically staged:** `connector/auto-connector.go` adds numeric-only mean/max envelope and frame threshold-bin counters for first input after the bounded stop, plus numeric WebSocket close status and whitelisted unexpected event category without text/audio/payload logging. Go protocol, input time, mute check, early source ACK, ALSA player and raw/VQE followup Rust remain unchanged. `connector/auto-connector_test.go` adds synthetic level-envelope, silence timeout and server EOF after ACK tests. To deploy later requires separate successful ARM CI, pinned release, Go-controller digest update AND matching local Termux phone remote Go SHA update, preserving original phone payload SHA. **The code currently installed on Mini 2 remains the prior safe Go; no new tests or audio on hardware should be run until stage and verifier are synchronized.**

## Prepared next hardware discriminator: numeric first-turn Go + coordinated phone verifier (2026-12-11 00:10 UTC)

**Exact public build succeeded:** `connector/auto-connector.go` at source commit `e997af913875e0a0721b6d01e9213b44cd3801f5`. CI [48678302709](https://github.com/indila334-lab/jacob-mini2/actions/runs/48678302709) SUCCESS; tested first Go input numeric threshold bins, 120-packet silent fallback, server EOF after listen.stop with source-release ACK, no PCM/text logging, existing Go source-release ACK and ALSA playback tests. Test explicitly proves that an EOF WITHOUT STT must not be interpreted as a complete first turn; it does **not** prove why the actual cloud closed.

Published independent prerelease [v2-dialogue-connector-firstinput-numeric-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-dialogue-connector-firstinput-numeric-20261211), ELF **SHA256** `87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a`, ARMv7 Go, 7,536,800 bytes. Previous physical installed Go remains `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`. This is a **numeric diagnostic**, not a protocol/fix claimed to restore reply.

**New combined stage** `r4diag/install_firstinput_numeric_from_termux.sh`, exact commit `63405e92829116ea209660bea55ada6d0e3ce9b4`, Git blob `e28407b6ebefeae8816809a0d7571dbf21fd136d`; `--stage-only` only. It checks prior phone `--verify` (which user physically proved after previous phone SHA correction), stock maind/quasar, restored previous failed trial, active R4diag Go exact previous SHA and controller pin, original R4 legacy SHA and unchanged raw-vs-VQE second capture SHA. It separately prepatches PHONE `check_remote_diag` Go SHA via exact escaped-quote `r4diag/patch_phone_new_go_digest.py` commit `66398abb9692a7da1fa4595d069af0ddcb2d96a2`, blob `8735250a00d164165e2720374049d60abe6fac74`, leaving phone local original `go_sha` and old R4 pins intact. Only THEN does it stage/commit newer Go and one controller pin, preserving copies and archiving the prior failed trial. Finally atomically updates the phone remote SHA expectation and runs phone `--verify`. On failure after remote commit, it compensates by restoring previous Go, controller, trial AND phone script from backups, leaving stock Alice running. It never uses `--live` or changes firmware. Host-only CI [48678981404](https://github.com/indila334-lab/jacob-mini2/actions/runs/48678981404) **SUCCESS 23/23 tests** including a fixture built from the owner's actual escaped Bash quote syntax. No live device work has occurred for this candidate.

**How to interpret prospective numeric log:** `JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120`, `INPUT_NUMERIC_MEAN`, `INPUT_NUMERIC_PEAK`, `INPUT_NUMERIC_ABOVE50`, `INPUT_NUMERIC_ABOVE200`, `INPUT_NUMERIC_ABOVE450`, `INPUT_NUMERIC_VOICED` represent mean-absolute amplitude of **post-VQE first-turn Go input**, not original physical mic. `BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE` is an integer close-status diagnostic; a generic EOF status cannot by itself prove server motive. `BACKEND_UNEXPECTED_EVENT_KIND` is a whitelisted category without body/text, if the backend sent an unhandled event. If input levels are tiny, investigate first VQE/source routing next; if strong but no STT, investigate Opus timing/format or backend ASR/protocol. Current second raw-vs-VQE probe is still staged and untouched.

**Physical state as of checkpoint:** previous Go + phone integrity are installed and confirmed, stock Alice restored after last failed voice trial. New Go numeric release is **NOT** yet installed, and a fresh --live is not appropriate until new stage and synchronized --verify pass.

## Separate work

The *second-turn* wake-free problem remains: physical prior test 936 Audio events, 16 calibration, 920 listening, post-VQE peak 37, threshold 266; no speech-onset. `raw-vs-VQE` source was staged safely but physical trial aborted on the unrelated first-turn queue bug. The separately compiled XiaoZhi-style continuous second-turn prototype passed host 22 + Rust binary 18 tests but is **NOT deployed**. Do not mix these two root causes.
