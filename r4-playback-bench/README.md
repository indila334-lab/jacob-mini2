# R4 playback: isolated HOST-only error-stage bench

**Date:** 2026-12-10, after physical R4 failed with `ALSA playback: Broken pipe`, `REPLY_PCM_MS=960`, `REPLY_TEXT=matches_stt`, and `JACOB_V2_RESTORE=confirmed`. Physical second turn did not occur.

**Status:** host-only diagnostic fix and simulation. **NO** device ARM binary, installer, live R4 run, production audio changes, R3 changes, firmware changes, or XiaoZhi calls. Independent controller source and old binaries remain untouched.

## What exactly is fixed

The old standalone player `../local-playback/pcm-output.c` writes the same `ALSA playback: Broken pipe` message for a failed `snd_pcm_writei` and failed `snd_pcm_drain`. Neither the user's real log nor `REPLY_PCM_MS=960` distinguishes those stages or establishes how many samples were physically audible.

`bench.py` reads that unchanged production C file, asserts six exact anchors, and generates a **temporary R4-only instrumented copy**. On error it reports `R4_PLAYBACK_FAILURE_STAGE=write|drain|params|input RC=<negative errno> FRAMES_ACCEPTED=<PCM frames successfully accepted by ALSA API>` while preserving the original error line. The code counts partial writes correctly. The extra marker is diagnostic: accepted frames ≠ frames audibly played. No successful `PCM_PLAYBACK_DRAINED_FRAMES=N` receipt is emitted on failures.

`mock_alsa.c` is a deterministic fake `libasound.so.2`, loaded by the temporary player via `LD_LIBRARY_PATH`; it **never accesses real sound hardware**. It records all bytes accepted by mock `writei` and records when mock `drain` completes.

## Reproduce with stock host compiler and Python

From repository root:

```bash
python3 experiments/alice-mini2/jacob-independent/r4-playback-bench/bench.py
```

Local tool trial on Linux: 5/5 PASS, C compiled with `cc -O2 -Wall -Wextra -Werror`. Cases:

1. One second of synthetic stereo S16LE 48kHz PCM: exact 192000 bytes reproduced by mock, `DRAIN_OK` then `PCM_PLAYBACK_DRAINED_FRAMES=48000` and clean exit.
2. Empty PCM never opens ALSA and never claims drain.
3. Injected `-EPIPE` during `snd_pcm_writei`: tagged **write**, no drain receipt.
4. Injected `-EPIPE` during `snd_pcm_drain`: tagged **drain**, no drain receipt.
5. Intentionally paused producer (350ms) with mock timeout 200ms: reproduces **write EPIPE**; no false receipt.

This mock does not recreate real Mini 2 ALSA hardware timing. The 350ms pause demonstrates a plausible underrun mode, **not** which stage the physical failure on 10 December used. Actual stage remains unknown until instrumented ARM binary is separately reviewed/built/tested, and owner elects a new bounded trial. The terminal previously showed stock config/process restoration; user-heard stock voice restoration not yet independently checked.

## Next engineering tasks

- Use the evidence to choose a dedicated **R4-only** timing/queue fix: measure inter-packet gaps vs hardware buffer capacity and test jitter handling without falsely claiming full playback. A blind `snd_pcm_recover` call can resume after xrun but may lose buffered audio, so it must **never silently imply bit-perfect/audio-perfect replay**.
- Investigate XiaoZhi `REPLY_TEXT=matches_stt` and 16.7s gap from `TTS_START` to first PCM separately. Log only protocol timings and text-class labels, not raw speech/credentials.
- Add an explicit listening/processing indicator after `JACOB_STREAM_WAKE`; current phone prompt after `JACOB_STREAM_ARMED` alone does not confirm wake. Do not insert a playback beep over an open microphone.
- Review `connector/device-dialogue.go` ordering: the next capture is opened only after `player.drain(ctx)` succeeds and `JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1`; this is **source-level** evidence, not proof of real ALSA drain. Never start a second microphone after a failed drain.
- **R3/R4 owner runners, device and stock Alice are untouched by this bench.** The active task is a physical R4 fix, not R5 installation or a return to the historical Quasar voice patch.
