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

