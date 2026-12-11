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
