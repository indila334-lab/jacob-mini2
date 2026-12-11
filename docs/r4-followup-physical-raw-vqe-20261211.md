# Physical R4diag two-turn test: first response succeeded; second raw channel nearly silent

Source of observations: owner Termux result at **2026-12-11 00:16 UTC** (user-provided actual device output). No speech/audio files, transcripts, device secrets, identifiers or private IP included in this checkpoint.

## First turn actually succeeded

The new combined Go numeric first-input stage printed all installed and stock verified markers before trial. Then the `--live` owner test:

- `JACOB_STREAM_WAKE`; `JACOB_DIALOGUE_HELLO_MS=2957`.
- `JACOB_DIALOGUE_INPUT_END_FALLBACK`, **120** 60ms packets = 7.2s.
- `INPUT_NUMERIC_MEAN=1`, `INPUT_NUMERIC_PEAK=20`, `INPUT_NUMERIC_NONZERO=26`, `INPUT_NUMERIC_ABOVE50=0`, `ABOVE200=0`, `ABOVE450=0`, `INPUT_NUMERIC_VOICED=0`. These are **post-VQE PCM amplitude** inside the Go process; do not infer entire wake pre-roll amplitude or actual cloud recognition text from scalar values.
- `INPUT_STOP_SENT`, `SOURCE_RELEASE_TRIGGER_INPUT_END`, `SOURCE_RELEASE_DURATION_MS=22`, `SOURCE_RELEASE_ACK`.
- `JACOB_DIALOGUE_STT_MS=7678`; `TTS_START_MS=7691`; `TTS_STOP_MS=11726`; `REPLY_PCM_MS=2820`; `TURN_PLAYBACK_DRAINED=1`.
- User **heard an answer to the first question**. `BACKEND_UNEXPECTED_EVENT_KIND=llm` recorded a safe event category only; no payload.
- Interpretation: the earlier first-turn queue-full problem is fixed; a successful reply is possible even with very low mean amplitude after the first wake. The backend may use an early/wake-pre-roll part of the stream, but this precise mechanism is **not demonstrated** by this log.

## Physical second turn did not trigger capture gate

- First reply was drained, next turn set `JACOB_FOLLOWUP_ARMED`; `LISTENING_READY` after **537 ms**.
- Exactly **936** follow-up VQE/PCM frames in roughly 30 seconds; **16 calibration**, **920 listening**, **0 dropped or wake** events.
- Calibration post-VQE mean **147**, max **1534** and min **0**. Original `RAW_CAL_MEAN=383` in the same initial 16 frames.
- During post-READY listening: original **RAW_LISTEN_MEAN=1**, **RAW_LISTEN_PEAK=84**; processed **VQE_LISTEN_MEAN=0**, **VQE_LISTEN_PEAK=61**; gate’s processed S16 level mean **0**, peak **25**. All `ABOVE_THRESHOLD=0`, `LONGEST_STREAK=0`.
- `FOLLOWUP_IDLE`, `DIALOGUE_FOLLOWUP_IDLE`, `DIALOGUE_TURNS_COMPLETED=1`, `CONVERSATION_ERROR=completion_marker_missing`. Stock Alice restored confirmed `JACOB_V2_RESTORE=stock_processes_and_config_verified`, `JACOB_V2_RESTORE=confirmed`. User reports Jacob **silent to second question**.
- Interpretation: the source of the near-silence is **upstream of VQE** in physical PDM mic lanes or their routing/ALSA feed. A broken adaptive mean-only speech threshold is now **not sufficient as a root cause**. Both pre-VQE and VQE levels during the follow-up are near zero. The initial calibration spike changes mean threshold but does not explain why all subsequent mic energy is tiny. **Do not blindly lower threshold or deploy the XiaoZhi-style continuous window** yet: it can forward silence/background and may not fix an inaudible source.
- Caveat: `RAW` is average across **four** microphone lanes after deinterleaving from six interleaved ALSA channels. It is not a per-channel diagnosis; event levels are integer-quantized S16 units. The log does not independently prove when the user spoke relative to the READY prompt, nor whether a particular physical mic lane carries signal.

## New offline next step (no physical deployment as of this note)

Original Pulsar Mini2 model at pinned upstream `Morvex885/pulsar` commit `0deaa72f29b768f2b05c9b12e414e7c84062a4e1` uses ALSA `default`, 48kHz S16, six channels: **0–3 physical PDM mic lanes**, **4–5 speaker-reference lanes**. `deinterleave` reads normalized f32 mic values from `i16` ALSA frames. Existing raw-VQE diagnostic measured `mics` prior to `eng.process` output and validated `raw-vs-VQE`.

Built a **build-time opt-in** only `followup/channel_diag_overlay.py`, composed *after* original SHA-locked `rawdiag_overlay.py`. It adds mean/peak and counts of 32ms frames with mean abs >= 100 for **each** of six raw ALSA lanes *after calibration*, no PCM/audio/transcript storage or send. Existing `FOLLOWUP_GATE`, readiness, hardware mute, explicit source stop/ACK, Go first turn, stock restoration and public older R4 binaries are untouched. `followup/build-followup-capture.sh` requires BOTH `JACOB_R4_RAW_LEVEL_DIAG=1` and `JACOB_R4_CHANNEL_LEVEL_DIAG=1`, disallows continuous-window study. Separate CI workflow `build-r4diag-channel-probe.yml` is the build gate. No installation or release until compiler/ARM ABI/tests succeed. Critical next discriminator: which physical mic lanes (0–3) show energy during a follow-up question, compared with speaker refs (4–5).

## Operational status

Owner phone battery was **7%** at trial. Do not start another live or SSH session until connected to power. Old R2/R3/R4 untouched, stock Alice currently restored.

## Offline 6-lane probe built and staged installer prepared (2026-12-11 00:25 UTC)

- CI [48680624017](https://github.com/indila334-lab/jacob-mini2/actions/runs/48680624017) **SUCCESS**: materialized exact pinned Pulsar+R4 raw/VQE source, added six interleaved S16 ALSA physical lane counters, passed **18 Rust tests**, ARMv7hf ELF/glibc audit and hash verification. Corresponding source preserved, no audio recording. ELF SHA256 `8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795`.
- Published independent prerelease [v2-followup-alsachannels-diag-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-followup-alsachannels-diag-20261211), with ELF, original source, license and SHA256SUMS. This is a staged candidate, **not installed** on Mini 2 yet.
- Stage-only Termux script `r4diag/install_followup_alsachannels_from_termux.sh` exact commit `cc58a500303c17c6032716f543dd6ad8fe599212`, Git blob `73985ccc9c470e9f4eb8b1934c0360bbdf11a90b`; verifies active raw/VQE previous followup SHA `d31f1bc...`, original legacy R4 followup SHA `4a5e402...`, existing numeric Go SHA `87ffd8...`, pin match to current controller and stock process/previous restored trial; changes only followup ELF and its single controller pin, retaining all other voice/Go/phone logic. Verifies existing `--verify` both before and after stage and uses backups, atomic swap and rollback. `--live` is never run by stage. It does NOT impose old log-content or phone-prompt text checks.
- Offline host-only CI [48681246395](https://github.com/indila334-lab/jacob-mini2/actions/runs/48681246395) **SUCCESS, 14/14 tests**, including exact controller Go untouched, Stage R2/R3/R4 protections preserved and shell syntax.
- **Physical next step requires owner phone connected to power:** the owner reported **7% battery**, so no further live/staging test is appropriate until charged. The numeric per-lane probe can answer whether one PDM mic channel has more energy than others, or all lanes are silent. No claim is made that this probe repairs speech input or that per-lane levels have been observed on the real device.


## Physical six-lane-stage followup trial, first backend abort (2026-12-11 00:34 UTC)

Owner safely staged exact six-lane followup ELF and controller pin; receipts: `R4DIAG_ALSACH_NEW_WAKEFREE_BINARY_INSTALLED`, `R4DIAG_ALSACH_STAGED_READY_SEPARATE_LIVE`, `R4DIAG_REMOTE_VERIFIED`, `R4DIAG_STOCK_RUNNING`. Then separate `--live` trial **did not reach turn 2**:

```text
JACOB_STREAM_WAKE
JACOB_DIALOGUE_HELLO_MS=3019
JACOB_DIALOGUE_INPUT_END_FALLBACK
JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=0 INPUT_NUMERIC_PEAK=12 INPUT_NUMERIC_NONZERO=22 INPUT_NUMERIC_ABOVE50=0 INPUT_NUMERIC_ABOVE200=0 INPUT_NUMERIC_ABOVE450=0 INPUT_NUMERIC_VOICED=0
JACOB_DIALOGUE_INPUT_STOP_SENT
JACOB_DIALOGUE_SOURCE_RELEASE_TRIGGER_INPUT_END
JACOB_DIALOGUE_SOURCE_RELEASE_ACK
JACOB_DIALOGUE_BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1
JACOB_AUTO_CONNECTOR_ERROR: failed to get reader: failed to read frame header: EOF
JACOB_V2_RESTORE=stock_processes_and_config_verified
JACOB_V2_RESTORE=confirmed
```

**Facts:** no `STT`, no `TTS`, no first spoken reply, `R4DIAG_FOLLOWUP_NOT_READY`, and **no `JACOB_FOLLOWUP_ALSA_CH0..CH5` metrics**, because followup source was never started. The installed six-channel ELF was **not tested**, only verified. `CLOSE_CODE=-1` is missing formal WebSocket Close frame, not a server error reason. First capture showed wake preroll **209 ms** (prior successful first turn had **247 ms**); first-turn audio sampled by Go for 120 packets was almost entirely zero.

**New plausible, testable timing issue:** existing `jacob_stream_capture.rs` only activates streaming on `FrontendEvent::Wake` and initially submits ~209 ms of VQE preroll. Therefore if the owner says **entire sentence** “Алиса, почему снег белый?” continuously at the early phone prompt *before wake receipt*, the actual question can be partly or largely past before stream activation; local Go records near-zero following audio even though spotter correctly recognized “Алиса”. This is a source-based **hypothesis**, not a proven fact about the user's speaking speed or cloud ASR. First TTS in the previous physical trial with similarly low Go levels makes the backend non-deterministic too. Don't infer root cause from `mean 0` alone because input mean covers post-wake PCM and may miss words in wake-adjacent preroll.

**Next controlled physical test when phone charged:** retain already-stage six-lane and current Go untouched; use existing verified `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live`; say **only wake word** “Алиса” in response to first phone prompt, then **after the printed confirmation** “ДЖЕЙКОБ УСЛЫШАЛ ПРОБУЖДЕНИЕ” immediately ask “Почему снег белый?” as a separate sentence (without repeating wake word). For second turn, wait for the **phone** “ВТОРОЙ ВОПРОС БЕЗ «АЛИСА»...” prompt, then ask followup immediately. This isolates wake/question overlap from physical lane dropout without changing code, thresholds or safeguards. If first still shows mean ~0, per-lane first-turn probe becomes necessary before another voice trial; repeated identical live tests are unhelpful.

Battery had been 7% before trials, so no additional SSH/voice runs until externally powered; stock restored confirmed.


## Owner correction, 2026-12-11 08:28 UTC: first-turn pause already used, reject timing explanation

User explicitly clarified that **on every first attempt** she says the wake word "Алиса", naturally pauses **one to two seconds**, then asks the full question. This is her long-standing normal routine with the stock assistant. An almost instant phone wake-receipt marker does not mean that she spoke the entire question before wake activation. **Discard the prior proposal that she should merely split the wake word and question: this controlled distinction was already present in failed and successful trials.** Do not ask for another identical `--live` based on a timing explanation. The first-turn Go post-VQE envelope stayed near zero in repeated tests; even a successful STT occurred with a near-zero mean level, so the scalar levels are insufficient to establish the cloud backend's actual recognized audio. The only six-lane diagnostic currently staged is for **follow-up turn 2**; it cannot report microphone lanes when the first turn aborts. Next code-level evidence should add numeric per-lane ALSA observations in **first** Rust capture before wake and after wake, preserving existing speech, wake, mute, ACK and stock restoration semantics. A physical retest should occur only after a distinct, tested diagnostic change, not by altering how the owner talks.

## Controlled source delta audit: first spoken reply vs first-turn EOF (2026-12-11 08:29 UTC owner request)

**Owner's correct methodological point:** compare the exact installed binaries and software delta from an actual successful reply at 00:15–00:16 UTC to first-turn abort at 00:29–00:34 UTC. Do not blame the owner's speaking pattern: wake word and 1–2s question pause were already present in both cases.

**Physical trace/installer comparison:**

| Physical component | Working 00:15–00:16 | Failed 00:29–00:34 | Changed? |
| --- | --- | --- | --- |
| R4diag Go XiaoZhi `jacob-auto-connector-arm` | `87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a` | same SHA, checked explicitly in channel installer preflight + commit | **No** |
| First Rust source `jacob_stream_capture` | prior first-utterance source, controller-pinned | same path and SHA pin (no first-source patch in staging) | **No** |
| Followup Rust source `jacob_followup_capture` | `d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3` | `8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795` | **Yes** |
| Shell controller `v2-dialogue-trial-r4diag.sh` | prior followup `verify_binary` digest | changed exactly one followup SHA in the line `verify_binary jacob_followup_capture ...`, verified by exact-byte patcher | **Only integrity pin** |
| Phone `r4diag-phone.sh` | verified | unchanged, `--verify` passing before and after | **No** |
| Previous trial directory | previous run in `v2-dialogue-trial-r4diag` | archived as `v2-dialogue-trial-r4diag.pre-alsach-20261211`, new trial directory created on subsequent `--live` | **Yes, trial bookkeeping** |

**Source-level execution proof:** public `connector/device-dialogue.go` selects `sourcePath:=first` for `i==0`, `sourcePath=followup` only for `i!=0`; `deviceSourceStart(...,i!=0)` invokes the first capture for turn one. Before that, `deviceExecutable(...,followup)` only calls `os.Lstat`/executable-mode checks, not `cmd.Start()`. On failed turn, `JACOB_FOLLOWUP_ARMED` was absent. `r4diag/patch_followup_controller_current_pin.py` explicitly substitutes ONLY the 64-byte SHA matched by `verify_binary jacob_followup_capture`, preserving all remaining controller bytes. Six-channel Rust ELF **could not have processed first-turn audio** during the failed attempt. Its deployment coincides with the failed first turn but does not demonstrate direct causation. No firmware, VQE settings, thresholds, first capture or Go TTS playback edits occurred between these physical runs.

**Two outcomes with the same first-input stack:** Success: input `MEAN=1 PEAK=20 ABOVE50=0`, `STT_MS=7678`, `TTS_START_MS=7691`, first reply played and drained, then second raw `MEAN=1 PEAK=84`, post VQE `MEAN=0 PEAK=61` before idle. Failure: input `MEAN=0 PEAK=12 ABOVE50=0`, `BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1`, bare WebSocket EOF with no STT/TTS, so second capture never started. **Even successful first turn had negligible post-VQE PCM envelope**. Tiny mean/peak difference cannot establish whether the backend saw speech, which part was encoded, or reason for disconnect. `-1` is no received close status, not proof of server-side intentional rejection. Previous first-turn EOF events already occurred before the six-channel probe was installed.

**Ranking by evidence:** (1) pre-existing first-turn input weakness / source routing or audio-content timing **and** variable backend response with a weak feed; (2) transient network/backend session EOF; both remain plausible and need independent measurements. (3) **Low likelihood** that new second-turn ELF directly caused first-turn regression because it never ran. Indirect installation side effects are not proven but can be checked by the preserved before-stage controller backup, unchanged Go/first ELF pins and identical phone runner. The next controlled diagnostic should be **first-source** pre/post-wake per-channel raw ALSA envelope plus Opus output counts and cloud event categories. Do not repeat unchanged live voice test or blindly undo the second-turn module as a purported first-turn fix.

## Cross-check of Dot's historical old-Go comparison (2026-12-11 08:35 UTC)

A parallel analysis by Dot compared an older **historically successful** Go source `85d35b9` (which releases producer only on `tts_start`) with current early release and correctly recognized that **WebSocket EOF** and **local Rust queue-full** are separate failures. Original source was independently reopened from exact public GitHub ref `85d35b9` and compared to public tag `v2-dialogue-connector-earlyrelease-20261211`. The old callback checks `kind!="tts_start"` and releases source at TTS only; early Go callback acts on both `"input_end"` and `"tts_start"` exactly once.

**Important clarification to avoid historical mixing:** The latest **real** successful first answer at 00:15 was *not* on old Go. Its log contains `JACOB_DIALOGUE_SOURCE_RELEASE_TRIGGER_INPUT_END`, which is only emitted by the newer early-release implementation. The later failed first answer at 00:29 also emitted **the same** `SOURCE_RELEASE_TRIGGER_INPUT_END` and confirmed release ACK. The current Go diagnostic ELF `87ffd8d...` was physically pinned in both. Consequently these **two closest real A/B trials do not differ by Go's source-release policy at all**. Rolling back early release would reintroduce a previously observed overflow hazard while failing to explain why identical Go sometimes received STT and sometimes EOF. A historical old-Go A/B remains useful for isolation only behind explicit revert safeguards and should not be mistaken for an already proven fix.

**Best joint next measurement, distinct responsibilities:** (a) numeric only from Go's existing manual connection: count successfully written 60ms Opus packets and bytes, timings from `listen.stop` to first inbound server event or EOF, last safely categorized event type and WebSocket close status (without speech, token, or payloads); (b) **independent** first-turn Rust mic input from four physical PDM ALSA lanes vs VQE post-wake during the 1–2s pause and spoken question. Without (b), (a) may only prove successful transmission of 120 nearly silent Opus packets. A mock backend may show lifecycle correctness but cannot authenticate user speech or the actual cloud server's cause for EOF. Existing second-turn channel probe runs only *after* first TTS fully drains, so failed first turns cannot produce it. No device change in this note.

## Physical 08:48–08:50 UTC trial, first succeeded AGAIN, second all channels near-silent (2026-12-11)

Owner ran a new physical R4diag trial after a guarded archival step; **original numeric Go SHA `87ffd8...` and original six-channel second capture `8b15155...` remain unchanged**, i.e., no new first-turn patch was installed for this live trial. Report from user supplied full Termux log:

```text
JACOB_DIALOGUE_TURN=1
JACOB_STREAM_WAKE
JACOB_DIALOGUE_HELLO_MS=3208
JACOB_DIALOGUE_INPUT_END_FALLBACK
JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=2 INPUT_NUMERIC_PEAK=25 INPUT_NUMERIC_NONZERO=29 INPUT_NUMERIC_ABOVE50=0 INPUT_NUMERIC_ABOVE200=0 INPUT_NUMERIC_ABOVE450=0 INPUT_NUMERIC_VOICED=0
JACOB_DIALOGUE_INPUT_STOP_SENT
JACOB_DIALOGUE_SOURCE_RELEASE_DURATION_MS=14
JACOB_DIALOGUE_SOURCE_RELEASE_ACK
JACOB_DIALOGUE_STT_MS=7687
JACOB_DIALOGUE_TTS_START_MS=7700
JACOB_DIALOGUE_FIRST_AUDIO_MS=14775
JACOB_DIALOGUE_TTS_STOP_MS=26087
JACOB_DIALOGUE_REPLY_PCM_MS=11400
JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1
JACOB_DIALOGUE_TURN=2
JACOB_FOLLOWUP_ARMED
JACOB_FOLLOWUP_READY_AFTER_MS=533
JACOB_FOLLOWUP_LISTENING_READY
JACOB_FOLLOWUP_DIAG_LISTENING_EVENTS=920
JACOB_FOLLOWUP_RAW_CAL_MEAN=776
JACOB_FOLLOWUP_RAW_LISTEN_MEAN=5
JACOB_FOLLOWUP_VQE_LISTEN_MEAN=1
JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD=0
JACOB_FOLLOWUP_ALSA_CH0_LISTEN_MEAN=5
JACOB_FOLLOWUP_ALSA_CH0_LISTEN_PEAK=114
JACOB_FOLLOWUP_ALSA_CH0_FRAMES_ABOVE100=0
JACOB_FOLLOWUP_ALSA_CH1_LISTEN_MEAN=4
JACOB_FOLLOWUP_ALSA_CH1_LISTEN_PEAK=101
JACOB_FOLLOWUP_ALSA_CH1_FRAMES_ABOVE100=0
JACOB_FOLLOWUP_ALSA_CH2_LISTEN_MEAN=5
JACOB_FOLLOWUP_ALSA_CH2_LISTEN_PEAK=104
JACOB_FOLLOWUP_ALSA_CH2_FRAMES_ABOVE100=0
JACOB_FOLLOWUP_ALSA_CH3_LISTEN_MEAN=5
JACOB_FOLLOWUP_ALSA_CH3_LISTEN_PEAK=107
JACOB_FOLLOWUP_ALSA_CH3_FRAMES_ABOVE100=0
JACOB_FOLLOWUP_ALSA_CH4_LISTEN_MEAN=0
JACOB_FOLLOWUP_ALSA_CH5_LISTEN_MEAN=0
JACOB_FOLLOWUP_ALSA_LISTEN_EVENTS=920
JACOB_DIALOGUE_TURNS_COMPLETED=1
JACOB_V2_RESTORE=confirmed
```

Owner **heard a full first reply** (roughly 15 s until first PCM from start of first Go turn, 11.4 s decoded PCM reply). Second question she spoke and Jacob did not answer. Four mic lanes had nearly identical mean=4–5 across 920 32ms frames and **zero** frames whose full-frame mean reached 100; speaker reference lanes 4 and 5 zero are uninformative without playback. The threshold gate never triggered, so second PCM was NOT offered to XiaoZhi. Interpretation: not a single defective mic lane; likely common ALSA input state/routing/gain/overlap after first reply. Caution: per-frame mean and peak are not sample-peak and do not alone prove speech was absent; during first Go turn we also see tiny post-VQE mean 2/peak25 *despite successful STT*. The previous 00:29 EOF occurred with unchanged first Go/first Rust stack: variable first response and systematically weak second signal are separate problems.

**Actual new build (not yet installed in physical device):** `firstturn/jacob_stream_capture.rs` was imported at exact verified Git blob `dbded244e8574c4a33c89182af517d8a10f343c6` from the old **read-only** laboratory into the public repo; source-only `firstturn/firstturn_levels_overlay.py` adds per-lane raw ALSA and post-VQE numeric aggregation before wake, first 32 frames after wake, and remaining after-wake frames. 11 Rust tests and ARMv7hf ABI passed in [48747861210](https://github.com/indila334-lab/jacob-mini2/actions/runs/48747861210), exact ARM ELF SHA256 `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c`, prerelease [v2-firstmic-sixlanes-diag-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-firstmic-sixlanes-diag-20261211). The separate stage-only installer `r4diag/install_firstmic_sixlane_from_termux.sh` (Git blob `1932fbbfaa3acc621b937ef97ac1277238ed5461`) passed **14/14** host-only safeguards [48748653375](https://github.com/indila334-lab/jacob-mini2/actions/runs/48748653375). It checks prior successful rollback, active Go `87ffd8...`, followup `8b15155...`, original R4 Rust and stock, rotates ONLY first binary and one controller SHA, backs up originals, archives last trial, then verifies phone. No cloud protocol, Go, threshold, followup or stock changes. It has NOT yet been physically staged. Recommended next controlled experiment: **stage only this first Rust mic diagnostic, leave Go unchanged**, one independent `--live` after staged verification, then compare first PREWAKE/POST0_1S/POSTAFTER1S lane levels to second LISTEN per-lane levels. Stage-and-live are separate owner actions.

**Additional Go audit assembled, but do not deploy alongside first source:** `connector/auto-connector.go` adds successful Opus packet count/byte sum and time/type of first server event/EOF after stop; mock backend EOF/no-STT, payload redaction and old source ACK tests passed [48748130598](https://github.com/indila334-lab/jacob-mini2/actions/runs/48748130598) and ARM Go SHA256 `2012688d2d1983940d9c7db271d80efcd5e3cfcc0eb740cbcda85c359bafccf8` released as [v2-dialogue-connector-transport-audit-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-dialogue-connector-transport-audit-20261211). Keep on shelf to isolate cloud EOF in a later, separate test; installing both binaries before a single run would confound source of behavior change.

## Physical stage result: first-turn six-lane capture installed (2026-12-11 08:55 UTC)

Owner's actual Termux output confirms SHA-pinned release/patcher verification, phone `--verify` passing before and after, SSH connection, live stock processes, prior first-turn SHA read-only verified, exact one first capture controller digest change, preservation of original controller and legacy R4 ELF, archive of prior trial and **`R4DIAG_FIRSTMIC_STAGED_READY_SEPARATE_LIVE`**, **`R4DIAG_FIRSTMIC_NO_VOICE_RUN`**. This verifies safe installation of first mic numeric six-lane probe `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c` and unchanged Go `87ffd8...` and followup `8b15155...`. **No voice experiment has yet run with the new first capture.** Next single owner action: independently `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live`; normal wake + 1–2s pause + question. Expect new `JACOB_FIRSTMIC_PREWAKE_*`, `POST0_1S_*`, `POSTAFTER1S_*` before/after wake; compare channel-level mean/peak against existing `JACOB_FOLLOWUP_ALSA_CH0..CH5_*` if second capture runs. Even if first backend EOFs, the first capture should report its numeric buckets when source is released. Interpret only measured values, never presume ASR success. Stock Alice restored in previous trial and unchanged by staging.

## Physical first+second per-lane ALSA comparison after verified FIRSTMIC stage (2026-12-11 08:57–08:59 UTC)

**Actual owner log**, after verified stage-only first Rust six-lane numeric ELF `b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c`, unchanged installed numeric Go `87ffd8...` and followup ALSA six-lane `8b15155...`. First-utterance path reached `JACOB_DIALOGUE_STT_MS=7668` and `JACOB_DIALOGUE_TTS_START_MS=7687`, first PCM write at 10995 ms, TTS stopped at 23152ms, `JACOB_DIALOGUE_REPLY_PCM_MS=12240` and `TURN_PLAYBACK_DRAINED=1`. User has not separately stated **what content** this particular first response said, only supplied full log. Treat STT/TTS success as reply existence, not confirmation of the recognition text.

| Physical window | Events | Raw ALSA mic0–3 means | Mic0–3 per-frame input sample peaks | Mean VQE | Peak VQE | 32ms frames with raw mic mean >=100 |
| --- | ---: | --- | --- | ---: | ---: | --- |
| First PREWAKE | 137 (4.38s) | 92,95,94,92 | 32765,32766,32765,32765 | 16 | 27500 | 15,10,15,15 |
| First POST0_1S | 32 (1.02s) | 2,2,2,2 | 20,20,25,14 | 0 | 1 | 0,0,0,0 |
| First POSTAFTER1S | 241 (7.71s) | 4,4,4,4 | 90,85,82,84 | 1 | 59 | 0,0,0,0 |
| Second FOLLOWUP_LISTENING | 920 (~29.44s) | 11,10,10,11 | 277,225,281,290 | 6 | 271 | 0,0,0,1 |

Additional physical first Go input: 120 encoded 60ms packets (fallback) with `INPUT_NUMERIC_MEAN=2`, `INPUT_NUMERIC_PEAK=31`, all above50/200/450=0, input stopped, source ACK after 19ms; `JACOB_STREAM_SAMPLES=143440`. Second: 16 calibration events then 920 listening, gate thresholds never hit, idle; `JACOB_DIALOGUE_TURNS_COMPLETED=1`, `JACOB_V2_RESTORE=confirmed`. Speaker reference lanes CH4 and CH5 measured zero in all windows, but when the speaker is not producing sound these zeros are expected and not diagnostic.

**Strongly supported new finding:** all four raw PDM mic lanes carry high-amplitude bursts in PREWAKE, then near-zero averaged samples immediately post-wake and for the rest of the same first recording, before the second-turn playback can affect anything. The four physical lanes behave similarly; second-turn near-silence is a continuation of an already-existing *post-wake* weakness, not something first appearing after playback or only after VQE. Note the nearly full-scale PREWAKE peaks may be very short clipping impulses and **do not prove ordinary spoken speech on their own**; 10–15 prewake 32ms frames with mean >=100 indicates measurable non-silent input. In the rest of first question 241 frames, zero above100, while owner consistently reports 1–2s pause after wake then speaks. That contradicts a pure VQE-only explanation. A successful cloud STT event despite near-silent after-wake PCM does not identify which audio segment was recognized. Current second followup gate cannot work with such levels unless underlying input is restored.

**Source inspection at exact pinned Pulsar `0deaa72f29b768f2b05c9b12e414e7c84062a4e1`:** `FrontendHandle::set_streaming(true)` merely updates `shared.stream` boolean, controlling emission of VQE `FrontendEvent::Audio`; it **does not directly set an ALSA gain, sound card mixer, PCM device, or mic switch**. `wake_handled()` only decrements `wake_pending`; `Shared::set_detection` would change epoch and trigger ALSA flush on unmute, but first Rust source does **not** call set_detection at wake. Frontend raw level probe runs on interleaved S16 after ALSA capture and before VQE processing output; the drop is already visible there. Upstream capture thread only calls `drop_frames()` / `prepare()` when `voice_epoch` changes after unmute; simple stream toggle is not such a change. Candidate causes remain underlying PCM capture content/device state and potentially sound-level measurement/data-path behavior, **not an identified call that mutes the hardware microphone at wake**. No proof of the physical cause yet.

**Next controlled step:** avoid another identical cloud `--live` and do not yet rotate Go or loosen the second speech gate. Build or run a distinct **read-only, no-network comparison of ALSA capture/mixer/PCM status before and after wake**, ideally with a 32ms sliding window of numeric level maxima to distinguish isolated full-scale clicks from actual sustained speech; preserve binary copies, source ACK and the stock restoration contract. If a hardware-side gain/routing change is discovered, verify with an isolated reversible experiment rather than changing both first Go and second wake-free gate. No new device modification in this entry.

## Root-cause correction: local speech gate is proven blocker for turn 2, physical attenuation is NOT proven (2026-12-11 09:03 UTC)

Owner challenged the assumption that weak ALSA levels prove hardware damage, because turn 1 gets STT+TTS despite quieter *post-VQE* signal than turn 2. Source verification establishes **two independent issues**:

1. First turn `firstturn/jacob_stream_capture.rs` opens after Pulsar Wake and unconditionally streams PCM; Go `connector/auto-connector.go` sends 120 60ms Opus packets and explicit `listen.stop` in manual mode on silent fallback, even if `INPUT_NUMERIC_MEAN=2` and 0 frames above50. Physical result: real cloud STT and TTS (response content itself not logged). **No local acoustic threshold blocks turn one.**
2. Followup `followup/jacob_followup_capture.rs` does **not output a single PCM frame until `followup/followup_gate.rs` reports `GateEvent::SpeechStarted`**, barring a separate spotter Wake recovery. The gate calibrates first 16×32ms chunks, then requires at least 3 **consecutive** chunks of mean-absolute VQE PCM >= `max(12,2 * calibration_mean)`. Physical calibration baseline=135, threshold=270; the maximum listening chunk=99, with 0 threshold crossings. Thus **the second question never reaches Go or XiaoZhi in these trials**, independently of whether that low-level PCM contains intelligible speech. This is a **deliberate custom Jacob local gate**, not a requirement of XiaoZhi.
3. Pulsar upstream `FrontendHandle::set_streaming(true)` only sets `shared.stream` and controls *emission* of processed audio; `wake_handled()` decrements `wake_pending`. Pulsar VQE can purposely suppress echo/background in its output, but the measured raw ALSA means also fall post-wake; this does NOT establish intentional ALSA mic muting by Pulsar or XiaoZhi. The before-wake window includes startup and the wake word and peaks at S16 saturation; it is **not comparable controlled speech**. It is premature to conclude "physical capture is faulty" from this A/B.
4. Generic upstream XiaoZhi v2.0.4 `main/application.cc` uses `MAIN_EVENT_SEND_AUDIO` separately from VAD indicator and on entering listening invokes `protocol_->SendStartListening(listening_mode_)` and `audio_service_.EnableVoiceProcessing(true)`. XiaoZhi websocket docs enumerate auto/manual/realtime. A native auto mode does not require this specific Jacob 2x/3-frame amplitude threshold. The **deployed Jacob Go is currently manual**, so replacing its mode outright is a separate protocol change and unwarranted.

**Most discriminating next isolated trial:** use already synthesized and independently CI-proven `JACOB_XIAOZHI_WINDOW_STUDY=1` [CI 48669123024](https://github.com/indila334-lab/jacob-mini2/actions/runs/48669123024) as design basis: after first verified playback drain and 16 32ms READY frames, forward **bounded** first ~7.2s of follow-up PCM *without our local 270 threshold*, honor physical mute at every input/write, retain one XiaoZhi manual session, explicit stop/ACK and rollback. Then check whether second gets real STT/TTS; successful second STT despite quiet input would indict gate policy, whereas empty/no STT would expose actual post-VQE speech weakness. Do not equate lack of STT with driver failure. Keep first Rust, Go, first-turn threshold logic and stock untouched in this experiment; do NOT install new transport-audit Go simultaneously. The offline window study is **not physically deployed or cloud-validated**. Ensure follow-up activation is explicit and bounded because continuous window sends room ambience/quiet to cloud even without detected speech.

**Immediate technical conclusion:** remote backend never had opportunity to recognize the second question. Calling this strictly a "broken microphone" was an overstatement; the guaranteed proximate cause is our local follow-up speech-onset gate.

## Owner-directed REMOVE local followup amplitude veto, source+ARM+stage ready (2026-12-11 09:14 UTC)

Owner specifically requested to **remove the custom R4 second-turn volume threshold** rather than change the microphone, Go or core assistant. Implemented exactly one opt-in source behavior difference in `followup/no_gate_after_ready_overlay.py` applied **after the previously pinned raw+six-lane ALSA numeric diagnostic source overlays**. First follow-up PCM frame after exactly 16 real 32ms READY frames is forwarded into the existing Go manual XiaoZhi session **without** `2×noise`/3-frame local amplitude permission check. Clear calibration/startup pre-roll before opening. Reuse existing 7.2s Go fallback, Rust source stop acknowledgement, hardware GPIO mute, per-frame write checks, maximum active budget, guardian stock restoration. **Sending quiet ambient sound during the explicit second listening window is expected; no recording or transcripts in diagnostics.** First Rust `b66d670...`, Go `87ffd8...`, original R3/R4, and stock service are untouched.

Offline 12 exact-two-edit/regression tests passed. 18 Rust unit tests and ARMv7hf ELF/glibc audit passed in public [build 48751620771](https://github.com/indila334-lab/jacob-mini2/actions/runs/48751620771), target head `09d7909319900b7e872972dc1055ced712e08dc4`. Artifact ARM followup SHA256 `76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6`. Corresponding AGPL sources, original license, checksums released as [v2-followup-no-local-gate-20261211](https://github.com/indila334-lab/jacob-mini2/releases/tag/v2-followup-no-local-gate-20261211), publish CI [48751929325](https://github.com/indila334-lab/jacob-mini2/actions/runs/48751929325) SUCCESS.

Stage-only, rollback-protected `r4diag/install_followup_nogate_from_termux.sh` exact commit `74673b1567cc179a9ba798d9a71c8e17c8141bc8` Git **blob** `d0ca9686df42a092cd79010578298bd19979904c`: verifies current followup `8b15155...`, unchanged first Rust `b66d670...`, unchanged Go `87ffd8...`, original R4 followup `4a5e402...`, previous trial `restored`, no client credentials in trial, live stock maind/quasar_launcher2; downloads exact SHA+source-only patcher, rotates ONLY followup binary and matching controller SHA, backs up originals, archives last trial only after successful swap, verifies phone `--verify`, **does NOT run a live voice trial**. Host 16/16 safety tests, Bash syntax and no-device pass [48752109741](https://github.com/indila334-lab/jacob-mini2/actions/runs/48752109741) SUCCESS.

**Owner has not run this installer on physical phone/column in this conversation yet.** Only after `R4DIAG_NOGATE_STAGED_READY_SEPARATE_LIVE` should she separately opt in to `--live`; test first wake and first audible answer, **say second question immediately after first answer when actual follow-up READY is printed**, no further local gate. Success proof still requires 2 real replies, `JACOB_DIALOGUE_TURNS_COMPLETED=2` and `JACOB_V2_RESTORE=confirmed`. A failure to get STT after sending post-READY PCM would be a different cloud/audio question and not evidence for the old local gate.

## ✅ PHYSICAL TWO-TURN SUCCESS: no local volume gate R4diag (2026-12-11 09:26 UTC)

**The earlier note above saying "not yet physically installed" is HISTORICAL and SUPERSEDED by this physical outcome.** Owner staged release `v2-followup-no-local-gate-20261211`, installer output included `R4DIAG_NOGATE_STAGED_READY_SEPARATE_LIVE` and `R4DIAG_NOGATE_NO_VOICE_RUN`. She then independently executed the original `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live`; **full genuine physical Mini2 log** reports:

```text
JACOB_DIALOGUE_TURN=1
JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=2 INPUT_NUMERIC_PEAK=44 INPUT_NUMERIC_ABOVE50=0 INPUT_NUMERIC_VOICED=0
JACOB_DIALOGUE_SOURCE_RELEASE_ACK
JACOB_DIALOGUE_STT_MS=7712
JACOB_DIALOGUE_TTS_START_MS=7731
JACOB_DIALOGUE_FIRST_AUDIO_MS=14272
JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1
JACOB_DIALOGUE_TURN=2
JACOB_FOLLOWUP_ARMED
JACOB_FOLLOWUP_READY_AFTER_MS=532
JACOB_FOLLOWUP_LISTENING_READY
JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE
JACOB_DIALOGUE_INPUT_END_FALLBACK
JACOB_DIALOGUE_INPUT_NUMERIC_FRAMES=120 INPUT_NUMERIC_MEAN=5 INPUT_NUMERIC_PEAK=39 INPUT_NUMERIC_ABOVE50=0 INPUT_NUMERIC_VOICED=0
JACOB_DIALOGUE_SOURCE_RELEASE_ACK
JACOB_DIALOGUE_STT_MS=7687
JACOB_DIALOGUE_TTS_START_MS=7689
JACOB_DIALOGUE_FIRST_AUDIO_MS=10216
JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=2
JACOB_DIALOGUE_TURNS_COMPLETED=2
JACOB_V2_LAUNCHER_EXIT=0
JACOB_V2_AUDIO_PATH=success
JACOB_V2_RESTORE=stock_processes_and_config_verified
JACOB_V2_RESTORE=confirmed
JACOB_V2_TRIAL_COMPLETE
```

**Conclusion:** First physical evidence of two complete real STT/TTS turns and stock service restoration in current R4diag. The second post-VQE stream remained objectively quiet (mean 5), **yet XiaoZhi processed input and produced its second response** when local threshold was bypassed; previously a calibration mean of 135 made the gate require 270 (2×) for three consecutive 32ms frames while observed max gate level was only 99. Thus self-imposed local gate, not necessarily broken microphone, was the confirmed proximal blockade. User has not separately provided *content* of latest second reply, so do not equate STT+TTS markers with verbatim faithful recognition or claim exact text.

**Architecture follow-through:** [🩵 docs/TURQUOISE_BOUNDARIES.md](TURQUOISE_BOUNDARIES.md) creates an explicit inventory, formulas, observed values, scope, positive-path tests and rollback for every threshold. [scripts/audit_runtime_boundaries.py](../scripts/audit_runtime_boundaries.py) provides an advisory read-only comparison of old 270 vs real 99; never block a launch. Distinguish HARD hardware/privacy/stock recovery boundaries from SOFT speech heuristics and avoid claiming platform "blocking" absent actual platform evidence. Do not gratuitously weaken real mute, source ACK, binary integrity or restore.
