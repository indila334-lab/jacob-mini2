# R5: OBSERVE-only stop → STT/EOF probe (11 Dec 2026)

**State:** offline tests and ARMv7hf compile PASS. **No hardware staging or physical test**, and the existing R5/R4diag binaries/controllers are unchanged.

## Why this exists

Across five Mini 2 R5 trials, successful and failed turns all sent 120 frames, `listen.stop`, and got LOCAL Rust source release ACK. The failed turns then hit `websocket.Read: EOF` before STT, with no explicit WebSocket close code. This is NOT a server receipt of `listen.stop` and does not establish a remote closure reason.

## Exact diagnostic delta

`prepare.py` first invokes the SHA-pinned `r5/prepare-r5-source.py` to materialize the SAME physically verified R4diag transport blob `825ad137e1c15ca51f0cdfd2d52716ed566fee87` and separate R5 supervisor. It then changes ONLY the TEMPORARY Go module's `main.go`, adding three numeric monotonic stamps from `listen.start`:

- `JACOB_DIALOGUE_LAST_OPUS_SENT_MS=N` immediately after the final frame's successful local WS write and detection of `INPUT_END_FALLBACK`;
- `JACOB_DIALOGUE_INPUT_STOP_SENT_MS=N` after the `listen.stop` local WebSocket write succeeds;
- `JACOB_DIALOGUE_BACKEND_READ_ERROR_MS=N` on an incoming WebSocket read error, alongside the existing `BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE` marker.

Existing `STT_MS=N` gives the alternate successful endpoint. Use subtraction `STT_MS - INPUT_STOP_SENT_MS` or `BACKEND_READ_ERROR_MS - INPUT_STOP_SENT_MS` per turn; **do not confuse successful local Write or Rust ACK with a server ACK**. No recording of PCM, speech text, server payload, credentials, or remote JSON.

Nothing changes in the executable control flow, amplitude gates, Opus codec, frame budget, source release, ALSA playback, parent R5 count budget, READY routing, guardian, or stock Alice. Original `r5/auto-connector-r4diag.go`, `connector/device-dialogue.go` and original R4diag ELF must stay byte-for-byte unchanged.

## Reproducible CI

[GitHub Actions 48815215119](https://github.com/indila334-lab/jacob-mini2/actions/runs/48815215119): **SUCCESS**

- 6 Python reversible-injection/unchanged-source tests PASS.
- 3 Go tests with real local mock WebSocket (`TestAutoAckFirstSourceReleasedOnManualStopBeforeBackendTTS`, `TestAutoAckManualStopCompletesDelayedBackend`, `TestR4ServerEOFWithoutSTTAfterListenStopFailsClosed`) PASS. Existing R5 guards and READY tests PASS.
- ARMv7 statically linked ELF built and archived as **`r5-stopeof-armv7-diagnostic-not-installed`** (GitHub Actions artifact ID `16538135724`).
- **ELF SHA256 `a01e86e3e205d718f8011b02fa9c12118a65fc7314ce2440e894a8c7f9317310`.** Original running R5 ELF SHA256 `8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716`. These MUST NOT be confused.
- The downloaded ZIP was independently inspected: it contains the ARM ELF and Apache-2.0 upstream license; extracted ELF SHA256 matches CI.

## Deployment status and next action

**Do not run the diagnostic binary through the existing R5 controller/phone preflight.** The current controller intentionally pins the original Go SHA and will reject the diagnostic one. Do not remove the pin or overwrite `v2-binaries-r5/jacob-auto-connector-arm` to force a run.

The next device-facing step, when needed, is a separate **stage-only** installer and matching controller/phone profile with exact diagnostic SHA, verified rollback and distinct trial namespace. That installer **has not been created or tested yet**. User must not be asked to repeat voice trials until the isolated instrumentation is properly staged and independently verified.

Physical raw vs VQE lane diagnostics and user prompt timing remain unmeasured; this experiment is **only** timing between local WS stop and STT/EOF.
