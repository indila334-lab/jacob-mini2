# XiaoZhi CoolKit XZ-01 versus Mini 2 R4diag: follow-up capture

Updated 2026-12-10 UTC. Public technical note. No credentials, source speech, waveform, personal logs or LAN details.

## Hardware identity and provenance

The comparison device was identified through its device/firmware menu as **CoolKit XZ-01, ESP32-S3, 16 MB Flash, 240×240 LCD, 2.0.4 Official Version**. This name is **not** evidence that its exact vendor firmware source is publicly available. We inspected the public upstream generic XiaoZhi ESP32 firmware **tag v2.0.4**; at that tag the published `main/boards` directory does not expose a `coolkit-xz-01` board folder. Hence board pins/codec selection and any vendor firmware patches remain unknown, and all XiaoZhi details below are common upstream implementation rather than proven XZ-01 device-specific code.

Source pointers, tagged to v2.0.4:

- https://github.com/78/xiaozhi-esp32/blob/v2.0.4/main/application.cc
- https://github.com/78/xiaozhi-esp32/blob/v2.0.4/main/audio/processors/afe_audio_processor.cc
- https://github.com/78/xiaozhi-esp32/blob/v2.0.4/main/audio/audio_service.cc

## Confirmed architecture differences

1. **XiaoZhi upstream ESP32-S3:** `AfeAudioProcessor::Initialize` configures Espressif audio front-end (`AFE_TYPE_VC`, `VAD_MODE_0`, `vad_min_noise_ms=100`). Under `CONFIG_USE_DEVICE_AEC`, it enables device AEC and disables local VAD; otherwise it disables AEC and enables VAD. Therefore AEC and VAD are **not necessarily on simultaneously** in 2.0.4. `AudioProcessorTask` uses `res->vad_state == VAD_SPEECH` versus `VAD_SILENCE` and forwards explicit `OnVadStateChange` events. It does *not* have the R4diag custom 16-chunk mean-volume threshold.
2. **XiaoZhi audio startup:** `AudioService::AudioInputTask` uses `audio_input_need_warmup_` with a `vTaskDelay(pdMS_TO_TICKS(120))`. Processor `Stop` resets its buffer using `afe_iface_->reset_buffer`. Audio input/processing/Opus encoding are run in dedicated tasks.
3. **XiaoZhi dialogue:** `Application::SetDeviceState(kDeviceStateListening)` enables voice processing and sends `SendStartListening(listening_mode_)`; speaking state usually turns off voice processing. When backend sends `tts.stop`, `Application::OnIncomingJson` goes to Listening again for any listening mode except manual. This is a persistent session/state-machine design, not a second one-shot process with calibration on every turn.
4. **Mini 2 R4diag:** first answer uses original source path and drained physical ALSA. The separately launched second `jacob_followup_capture` gets `FrontendEvent::Audio` from Pulsar, which obtains Yandex `VQE_OMNI` postprocessing output. Its current `FollowupGate` calibrates 16×512-sample frames (0.512 s), then uses 3 consecutive frames above max(2×arithmetic-mean-calibration,12). No dedicated speech-VAD signal is currently used in this R4diag gate.
5. The above differences explain *where to investigate*, not what the exact Mini 2 failure is. The upstream XiaoZhi software does not directly run on Mini 2 hardware without porting an audio HAL and speech pipeline.

## Real Mini 2 result and next discriminator

Physical staged READY release succeeded; live test: first response audible; second mic `JACOB_FOLLOWUP_LISTENING_READY` after 534 ms, 936 audio events, 16 calibration + 920 listening, but one-turn timeout. Calibration min 0 max 1677, **mean 133**; post-ready listening mean 1 peak 37, threshold **266**, above-threshold count 0. Stock Alice restored confirmed.

**Important:** we have **calibration min/mean/max**, not its ordered 16-point distribution; the spike's exact position and origin are unknown. This observation does not establish that the user's speech was picked up by the raw hardware mic. Lowering the threshold alone may create false positives or fail if post-VQE speech is missing.

- **Already installed on real Mini 2:** opt-in R4diag raw-versus-VQE numeric-only diagnostic `v2-followup-rawlevel-diag-20261210` binary SHA256 `d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3`; owner phone output confirmed `R4DIAG_RAWDIAG_STAGED_READY_SEPARATE_LIVE`, `R4DIAG_RAWDIAG_NO_VOICE_RUN`, normal Alice running. **No live raw-level measurement yet.** Only this isolated diagnostic was changed; legacy R4 remains untouched.
- **Next one device test:** separate `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live`; user speaks first question at prompt, waits for `LISTENING_READY` prompt, then speaks second question without wake. The resulting read-only counters `RAW_CAL_MEAN`, `RAW_LISTEN_MEAN`, `RAW_LISTEN_PEAK`, `VQE_LISTEN_MEAN`, `VQE_LISTEN_PEAK` distinguish physical input low versus VQE suppression. The second answer is not guaranteed. Verify stock restore after.
- **Offline median suggestion:** `followup/gate_median_study.rs` tests 8 synthetic cases on artificial 16 frames and silence. Public Actions [48667815287](https://github.com/indila334-lab/jacob-mini2/actions/runs/48667815287) **SUCCESS**. Example compatible with observed aggregates: [1677,451,14 zeros] -> arithmetic baseline 133, threshold 266; median baseline 0, threshold 12, where a hypothetical 37-amplitude sustained voice can be detected. The distribution is *synthetic*, not recovered from real device. Median alone **also triggers sustained environmental energy >=12**, so cannot substitute for true VAD without safeguards and validation. No median code is installed.

## Decision rule

1. If raw level rises strongly during deliberate second question but post-VQE remains ~zero, investigate incorrect Yandex VQE output selection, AEC reference, initialization state, gain and buffer/epoch handling. Do not lower gate yet.
2. If both raw and VQE remain near zero, check ALSA input routing, actual microphone mute/permissions, gain and whether question was spoken after readiness.
3. If both raw and post-VQE carry sustained voice but gate remains idle, adapt robust calibration (trimmed mean/median) plus explicit VAD-like temporal validation in a **separate**, off-line-tested release.
4. Do not change old R3/R4, firmware, stock Alice startup, Go client, PCM player or existing recovery logic in this investigation.
