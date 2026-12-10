# Jacob V2 · wake-free follow-up capture (experimental)

Only the **second turn** after a verified playback drain. No existing binary is replaced.

- Linux ARMv7hf Mini 2, audio via the same pinned Pulsar AGPL 3.0 source used by the proven first turn.
- Requires an external owner to have exclusive audio access. This binary does not start/stop Yandex services, install firmware or connect to a network.
- On start: VQE streaming enabled but wake-word detection is NOT required to activate the follow-up.
- Ambient level measured for the first 16 audio chunks (512 samples each); three successive chunks above a calibrated threshold start the stream. 12 chunks of pre-roll limit missed syllables.
- 30-second bounded idle period, exit code 3 and \`JACOB_FOLLOWUP_IDLE\`; no PCM is sent while waiting.
- After speech starts, it sends 16kHz mono to standard output, and ends only after the external controller sends the same authenticated stop byte and waits for source-release receipt.
- Microphone mute, bad model, queue overflow and timeouts are errors. No raw PCM/audio transcript is logged or written to disk.
- **Not tested on hardware yet.** Microphone sensitivity and false triggers need physical calibration.
- Building with \`build-followup-capture.sh\` includes corresponding upstream source and license; the materializer verifies every pinned git blob.

This component alone does not provide a multi-turn conversation. A separate supervisor must keep the XiaoZhi session alive, restart the capture only AFTER actual speaker drain, open a fresh output player per turn, and handle idle/failure. The proven first-turn path is unchanged.

Source: [Morvex885/pulsar](https://github.com/Morvex885/pulsar), AGPL-3.0.
