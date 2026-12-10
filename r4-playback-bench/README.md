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
python3 r4-playback-bench/bench.py
```

Host CI will independently verify the five cases. C is compiled with `cc -O2 -Wall -Wextra -Werror`. Cases:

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

## Next isolated R4 experiment: startup jitter prebuffer (2026-12-10)

**Actual public GitHub Actions run:** [48597142964](https://github.com/indila334-lab/jacob-mini2/actions/runs/48597142964) finished **success**. The job log contains both `R4_HOST_BENCH_5_OF_5_PASS` and `R4_JITTER_BENCH_8_OF_8_PASS`, verified separately in GitHub. All 13 tests are **mock/host-only**, not a physical Mini 2 R4 repair.

New files:

- `pcm-output-r4-buffered.c`: independently named R4 candidate. It reads a bounded 500ms PCM prefix (96,000 bytes for 48kHz S16LE stereo) **before opening ALSA**. A shorter utterance is flushed at EOF. After the initial prefix it plays remaining packets by streaming; it does not guarantee resistance to later stalls. The player differentiates write/drain failures and emits `PCM_PLAYBACK_DRAINED_FRAMES=N` **only** after clean ALSA drain and close. No automatic `snd_pcm_recover`; no false claim of audible fidelity on -EPIPE. This is **not** installed on any device.
- `jitter_bench.py`: 8 deterministic fake ALSA tests in the public CI, including reproduction of the legacy 350ms startup stall, successful complete-byte playback for the new variant under that startup stall, short 200ms answer, late stall expected fail-closed, forced write/drain EPIPE, empty stream, and contiguous full stream.

Run from the public repo root:

```bash
python3 r4-playback-bench/bench.py
python3 r4-playback-bench/jitter_bench.py
```

**Limits:** The mock's XRUN clock is intentionally simple and does not model actual sound hardware ring-buffer scheduling or packet delays from XiaoZhi. 500ms startup buffering adds up to 500ms initial latency and cannot hide later stalls. It does **not** fix the independent `REPLY_TEXT=matches_stt` problem or the ~16.7s server-side TTS-start-to-first-audio lag, and it does not establish whether the actual 10 Dec hardware -EPIPE originated from `snd_pcm_writei` vs `snd_pcm_drain`. Next: host-only cloud event/timing analysis and a non-invasive wake/processing confirmation path, then separately approved diagnostic hardware R4 trial. R3 and the existing R4 device binaries must remain byte-identical until the hardware trial is explicitly prepared.

## ARMhf artifact for future bounded R4 trial

**Public GitHub Actions run [48597722022](https://github.com/indila334-lab/jacob-mini2/actions/runs/48597722022): completed/success.** Job host-before-cross-build passed all 8 R4-only jitter/mock ALSA gates. Dependent ARM cross-compile job succeeded with pinned Zig 0.14.1, strict `-Wall -Wextra -Werror`, ARM 32-bit EABI5, `/lib/ld-linux-armhf.so.3`, max needed GLIBC **2.4** (within 2.23 ceiling). Upload-artifact succeeded; artifact ID **16430260283**, name `jacob-r4-buffered-player-armhf-candidate`, expires **17 Dec 2026 16:50 UTC**. The ZIP contains `pcm-output-r4-buffered-armhf`, `SHA256SUMS`, and `elf-versions.txt`. Archive ZIP digest `sha256:77f966d0d1d2d64500a10f9729a1c285b16cb409bebb09747744a42565a73085`; **this is ZIP hash, not the inner ELF's hash**. For the device binary digest, use the bundled `SHA256SUMS` when needed. **Not downloaded to the device or installed, not confirmed executable on actual Mini 2.** Preserve R3/R4 installed binary digests; only a separate diagnostic R4 trial should later stage the candidate.

## Passive cloud-to-speaker timing telemetry (2026-12-10)

In the public R4-only Go sources `connector/auto-connector.go` and `connector/device-dialogue.go` added non-content technical markers, without changing audio routing or source-release handshake:

- `JACOB_DIALOGUE_TTS_START_MS`: when XiaoZhi TTS start is processed (baseline is client `listen/start`).
- `JACOB_DIALOGUE_SENDER_JOINED_MS`: outbound microphone audio sender stopped.
- `JACOB_DIALOGUE_SOURCE_RELEASE_BEGIN` and `SOURCE_RELEASE_DURATION_MS`: timing of physical source release/ACK.
- `JACOB_DIALOGUE_PLAYER_START_BEGIN` and `PLAYER_START_DURATION_MS`: process creation for playback.
- `JACOB_DIALOGUE_OUTPUT_READY_MS`: source released and playback child spawned.
- `JACOB_DIALOGUE_FIRST_PACKET_READ_MS`: first received XiaoZhi audio websocket frame, timestamp sampled after websocket read **before** dispatch. Can precede OUTPUT_READY if sound arrives while source is releasing.
- `JACOB_DIALOGUE_FIRST_PACKET_HANDLED_MS`: event delivered and packet decoded.
- `JACOB_DIALOGUE_FIRST_PCM_WRITTEN_MS` and historical `FIRST_AUDIO_MS`: bytes accepted by local player **pipe**, NOT audibly played by hardware. The successful `PCM_PLAYBACK_DRAINED_FRAMES=N` remains sole source-controlled receipt for clean ALSA drain. No transcript/PCM/token is included in diagnostic markers.

**Actual public GitHub Actions run [48598787123](https://github.com/indila334-lab/jacob-mini2/actions/runs/48598787123) = completed/success**: Go fixture tests for acknowledged source release, two-turn session, and drain-error ordering passed; cross-compiled a **separate** 32-bit ARMv7 static diagnostic client. Artifact ID `16429349207`, name `jacob-r4-timing-connector-armv7-diagnostic-not-installed`, expires **17 Dec 2026 16:56 UTC**; ZIP sha256 `5d103f1af8bbfc7b572be1ab85e980bb86bbd9f24d437f04262ccb43a2dc9d2a` (ZIP digest, not actual ELF). This source and build have **not** been installed or run on Mini 2, therefore the original 16.7-second hardware delay remains unexplained. Stock R3 and the owner's prior installed R4 remain byte-identical.

**Future bounded physical R4 diagnosis:** first ensure reliable stock Alice restoration and don't repeat the unmodified R4 trial. Stage isolated diagnostic binaries only after validating their SHA256, guard/rollback and device space. After first wake and complete cloud turn, measure timing gaps:
`OUTPUT_READY_MS - TTS_START_MS` (source/capture handoff overhead),
`FIRST_PACKET_READ_MS - TTS_START_MS` (when audio actually arrived),
`FIRST_PCM_WRITTEN_MS - FIRST_PACKET_HANDLED_MS` (local write latency).
Interpret only after checking ordering and source receipt; never infer acoustic play time from these values. In parallel, `REPLY_TEXT=matches_stt` remains a separate protocol/content-quality issue, and user-facing wake acknowledgment remains to be implemented.

