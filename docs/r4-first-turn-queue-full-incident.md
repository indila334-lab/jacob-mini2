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

## Separate work

The *second-turn* wake-free problem remains: physical prior test 936 Audio events, 16 calibration, 920 listening, post-VQE peak 37, threshold 266; no speech-onset. `raw-vs-VQE` source was staged safely but physical trial aborted on the unrelated first-turn queue bug. The separately compiled XiaoZhi-style continuous second-turn prototype passed host 22 + Rust binary 18 tests but is **NOT deployed**. Do not mix these two root causes.
