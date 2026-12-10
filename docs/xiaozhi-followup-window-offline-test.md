# XiaoZhi-style continuous second question: offline experiment only

**11 December 2026**, public `indila334-lab/jacob-mini2`. No physical cube access needed for this comparison and no physical Mini 2 changes.

## Verified source comparison (XiaoZhi upstream tag v2.0.4)

- `main/audio/processors/afe_audio_processor.cc` lines 127–169:
  After `fetch_with_delay` returns a processed frame, its VAD callback announces changes in `VAD_SPEECH` versus `VAD_SILENCE`. The output callback **independently** buffers/forwards processed audio. This is not an amplitude-gated start of transmission.
- `main/application.cc` lines 572–589:
  `MAIN_EVENT_SEND_AUDIO` sends queued audio packets with `protocol_->SendAudio`, and the separately handled `MAIN_EVENT_VAD_CHANGE` refreshes the LED when listening. In `tts.stop`, automatic listening mode returns to `kDeviceStateListening`.
- **Limit:** these are published generic XiaoZhi v2.0.4 upstream paths, not a confirmed exact dump of the CoolKit XZ-01 2.0.4 vendor build.

## Actual existing Jacob architecture

- `connector/device-dialogue.go` holds a single `*leonXSession` outside its two-turn loop. **The cloud connection is already retained.** First turn uses `jacob_stream_capture`; second uses separate `jacob_followup_capture`. Audio does not reach the server until `deviceSource.awaitFirst` yields PCM; the current follow-up process waits for the volume gate to declare `SpeechStarted`.
- The current real Mini 2 log: listening after ready with 920 frames, peak **37** after VQE; calibration mean **133**, adaptive threshold **266**, above-threshold events **0**. So Go was never given first PCM from the follow-up.
- Already staged on owner's red Mini 2: R4diag numeric-only raw vs VQE probe `R4DIAG_RAWDIAG_STAGED_READY_SEPARATE_LIVE`, stock Alice unchanged, **no physical live raw-vs-VQE result yet**.

## Experiment now authored in public GitHub (NOT deployed)

- `followup/xiaozhi_window_offline.rs`: pure offline state-machine model, 14 Rust unit tests. Post-first-playback-drain ownership, 16 received frames for VQE warmup, send every subsequent frame **including quiet speech or silence**, 7.2s policy budget, no algorithmic speech declaration, no output after physical mute, immediate stop on server close, retain same symbolic session.
- `followup/xiaozhi_window_overlay.py`: SHA-locked source-only adaptation of actual `jacob_followup_capture.rs`; clears calibration/warmup pre-roll on READY and opens PCM on first **post-ready** Audio event without waiting for 2×/3-frame amplitude gate. Physical mute check, pipe ACK release, timeout, rollback/stock ownership remain untouched in original path. This patch is experimental and not the installed R4diag.
- `followup/test_xiaozhi_window_overlay.py`: eight host safety/source checks covering exact reversible modification, not patching already changed sources, mute/ACK guards, no new cloud commands and no direct device operations.
- `followup/build-followup-capture.sh`: opt-in only `JACOB_XIAOZHI_WINDOW_STUDY=1`, cannot combine with raw-level overlay. Its default build and currently deployed binary stay identical.
- CI: `.github/workflows/test-xiaozhi-followup-window-offline.yml` for policy only; `.github/workflows/build-xiaozhi-followup-window-offline.yml` for host+ARM materialization. Check Actions conclusions before reporting successful build.

## Bench outcome: PASS (2026-12-10 23:08 UTC)

Public GitHub Actions **[48669123024](https://github.com/indila334-lab/jacob-mini2/actions/runs/48669123024) SUCCESS**:

- 8 exact-source/non-deployed overlay checks passed in Python; 14 standalone Rust policy tests passed, including quiet input, silence, physical mute at startup/after warmup/during streaming, late pre-write mute, max duration and session token preservation.
- The **actual opt-in materialized follow-up Rust source** compiled and passed its **18 Rust binary/unit tests**, and its experimental ARMv7hf ELF passed the glibc ABI audit (`JACOB_PULSAR_ARMHF_ABI_OK (2,18)`), artifact upload succeeded.
- Artifact: **[jacob-r4diag-xiaozhi-window-offline-armhf](https://github.com/indila334-lab/jacob-mini2/actions/runs/48669123024/artifacts/16466147049)**; uploaded ZIP digest `sha256:a633e646c8efa725577361cc658565a4db4819848b4b970bc512e20d293631d6`. This is a **CI artifact, not a released or installed version**.
- This test uses `JACOB_XIAOZHI_WINDOW_STUDY=1` only in CI build. Default and prior releases remain unaltered. Hardware Mini 2 did **not** run this mode, cube not connected.
- Caveat: server-side response to silence/noise cannot be validated by purely local tests. Host policy distinguishes `forward` from `recognized speech`; the real backend might still transcribe environmental noise. The already-installed `raw-vs-VQE` diagnostic is important because bypassing the gate will not repair an inaudible post-VQE waveform.

## Privacy and limits

**This is NOT equivalent to VAD:** a continuous listening window forwards background sounds/silence to XiaoZhi while active. This requires explicit local activation, no infinite retries, bounded duration, hardware microphone mute obeyed before capture and before every pipe write, a preserved source-release ACK and automatic return to stock after the two-turn experiment. Synthetic model tests cannot validate cloud response or suppress unwanted cloud transcripts. An offline test proving silence does not locally mark speech **does not** prove the server will not respond to environmental noise; physical server test requires separate opt-in and rollback after reliable safety/build checks.

The proposed approach removes the known local volume gate blockage. It does **not yet** prove the second VQE waveform contains intelligible speech, hence the separate raw-versus-VQE diagnostic remains valuable. No need to plug in or connect the cube to study this source.
