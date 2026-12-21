# Jacob · Mini 2 🩷

<p align="center">
  <a href="README.md">🇷🇺 Русский</a> | <strong>🇬🇧 English</strong>
</p>

<p align="center">
  <img src="https://github.com/user-attachments/assets/e74e0700-6ff3-4595-85c4-0dc1dad8b828" alt="Two assistants, one red Mini 2: Alice controls the smart home and Jacob, powered by XiaoZhi AI, handles voice conversations" width="1000">
</p>

## 🌸 Two Mini 2 guides

| ① Alice + Jacob | ② Firmware .46 |
| :--- | :--- |
| **[Setup from scratch (Russian) →](docs/INSTALL_FROM_ZERO.md)** · [Quick Duo1 guide (English)](docs/DUO1_PHONE_GUIDE_EN.md) | **[How we recovered .46 (Russian) →](docs/MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md)** · [Check version (English)](docs/MINI2_FIRMWARE_46_EN.md) |
| Complete sequence for a new Mini 2: firmware, SSH, XiaoZhi account binding, Duo1, and persistent setup (Russian). | Verified successful PC/router procedure, with commands and source references (Russian), plus an English version check. |

**What you get:** Alice controls the smart home and Jacob handles conversations through XiaoZhi. Start with the [complete setup path (Russian)](docs/INSTALL_FROM_ZERO.md) or the [Duo1 guide (English)](docs/DUO1_PHONE_GUIDE_EN.md).

**Do I need a XiaoZhi cube?** No. The client runs on the Mini 2. You need [a prepared speaker and your own access](docs/DUO1_PHONE_GUIDE_EN.md#1-what-must-already-be-in-place) and a bound XiaoZhi client. [Fresh Termux setup](docs/DUO1_PHONE_GUIDE_EN.md#termux) downloads the software including the [player](duo1/README.md). [Persistent storage and autostart](docs/DUO1_KEEP_EN.md) are separate steps.

<p align="center">
  <strong>One red speaker. Two independent assistants. Two different roles.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Alice-smart%20home-ED4DA3?style=for-the-badge" alt="Alice: smart home">
  <img src="https://img.shields.io/badge/Jacob-XiaoZhi%20AI-D81B83?style=for-the-badge" alt="Jacob: XiaoZhi AI">
  <img src="https://img.shields.io/badge/Mini%202-Duo1-FF8BC7?style=for-the-badge" alt="Mini 2 Duo1">
</p>

## 🎀 Project milestone · December 21, 2026

**Alice and Jacob, an independent voice assistant powered by XiaoZhi AI, coexist on a single Yandex Station Mini 2.** Alice retains the original smart-home functions, while Jacob provides voice conversations.

| 🌸 Alice | 🩷 Jacob / XiaoZhi AI |
| :--- | :--- |
| Lights and smart-home control | Open-ended voice conversations |
| Native music and commands | Responds to «Джейкоб» (Jacob); **the reply voice is selected in XiaoZhi** |
| Original speaker functions | Multi-turn dialogue |

### What we have achieved

- 🩷 **Coexistence:** the owner confirmed that she can talk to Jacob while Alice remains available.
- 🩷 **Live voice dialogue:** Duo1 delivered ten responses, with 56.10 seconds of received and played audio recorded in the test report. The spoken reply voice is selected in **XiaoZhi Console → Configure**; the [short readiness chime](docs/DUO1_SOUND_AND_VOICE.md) is generated locally by Jacob (guide in Russian).
- 🩷 **Independent wake name “Jacob”:** a small locally trained speech classifier is embedded in the Mini 2 client. Duo1 already recognizes this name without any wake-name setting in the XiaoZhi Console, and Alice keeps her own name. [Training and tests (Russian)](https://github.com/indila334-lab/jacob-mini2/blob/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/wake/README.md). The owner reports consistent responses in daily use; that is an observation, not a new benchmark.
- 🩷 **No need to keep Termux open:** the running instance continued working after the app was closed.
- 🩷 **Persistent storage:** the Duo1 bundle has been saved and verified using SHA-256 without stopping the running instance.
- 🔊 [Jacob silent after Alice plays music?](docs/DUO1_PCM_EN.md) We confirmed the PCM cue and speech on the Mini 2, saved the fix and retained the previous version for rollback.
- 🩷 **Autostart enabled:** the device returned `BOOT=NEXT_BOOT` in its status report.
- 🎀 **Next milestone:** verify autonomous startup after a future power cycle. No reboot has been performed for this test yet.

> **Status:** coexistence has been demonstrated on real hardware. Autostart is configured and enabled; actual startup after reboot remains unverified. Voice conversations use the XiaoZhi cloud service.

**Evidence:** [Current status and device report (Russian)](https://github.com/indila334-lab/jacob-mini2/blob/mini2/jacob-switch-20261215/docs/CURRENT_STATE.md) · [Duo1](https://github.com/indila334-lab/jacob-mini2/commit/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3) · [Persistent copy](https://github.com/indila334-lab/jacob-mini2/commit/755c3196b30a90c6a31f067b85a7a1e1ced46036).

---

## 🌷 Documentation and project history

Start with the [current project status](https://github.com/indila334-lab/jacob-mini2/blob/mini2/jacob-switch-20261215/docs/CURRENT_STATE.md), [continuation guide](docs/START_HERE.md), [timeline](docs/ACTIVITY_TIMELINE.md) and [boundary checks](docs/TURQUOISE_BOUNDARIES.md).

The [active working branch](https://github.com/indila334-lab/jacob-mini2/tree/mini2/jacob-switch-20261215) contains builds and verified results. The historical table below describes earlier stages, not the current capabilities.

## Why Jacob exists

A smart speaker already contains a microphone array, speaker, buttons and a computing module. Jacob explores using this hardware with the XiaoZhi voice service instead of rebuilding speech recognition, language modeling and speech synthesis from scratch.

The goal is an independent conversational assistant running on the device itself, without requiring a phone or computer to remain running.

We document both successes and failures: what was tested, why earlier approaches were insufficient, and which results were actually demonstrated. We hope this helps other researchers avoid repeating the same work.

## Historical test snapshot · December 10, 2026

**Historical only:** R4diag subsequently produced two responses in one physical session on December 11. A reboot on December 12 removed the temporary runtime. See the [timeline](docs/ACTIVITY_TIMELINE.md) for these developments.

| Component | Status at the time | What was tested |
| :--- | :--- | :--- |
| Microphone path | Tested separately | PCM capture from the hardware frontend and local activation in a limited experiment |
| XiaoZhi cloud exchange | Tested separately | Audio upload and receipt of a spoken response |
| Speaker | Tested separately | PCM playback with confirmed ALSA drain |
| Meaningful voice response | Tested with a recorded question | Response played on the Mini 2; recording and cloud processing were handled through the phone |
| Coordination of V2 components | Bench tested | Capture completion and playback start coordination |
| Emergency watchdog | Tested on hardware with test processes | Owner-process failure detection and termination of the project's own test process |
| Complete live V2 conversation | Not yet demonstrated at that stage | No accepted hardware test at the time |
| Independent emergency recovery | Incomplete at that stage | A verified restoration mechanism was still needed |
| Persistent installation, Jacob wake name and multi-turn conversation | Planned at that stage | Not presented as implemented in the historical snapshot |

## Architecture

```mermaid
flowchart LR
    A[Local activation] --> B[Microphone frontend]
    B --> C[XiaoZhi client]
    C --> D[Response decoding]
    D --> E[ALSA and speaker]
    C -. Capture stop request .-> B
    B -. Capture completion .-> C
    F[State management] --> B
    F --> E
    classDef rose fill:#fff0f8,stroke:#e451a8,color:#831653
    class A,B,C,D,E,F rose
```

The documented architecture separates a Rust audio-input frontend, a Go cloud-protocol client, a C player, and a coordinating launcher. Hardware access and the original system lifecycle are not part of the published starter kit.

## Explore the project

1. [Experiment history](docs/HISTORY.md): what we tried, why, and what happened.
2. [Architecture and contracts](docs/ARCHITECTURE.md).
3. [Safe bench tests](docs/TESTING.md): tests that can run on a regular computer without the speaker, microphone, cloud service or credentials.
4. [Troubleshooting](docs/TROUBLESHOOTING.md) and [roadmap](docs/ROADMAP.md).
5. [Contributing](CONTRIBUTING.md) and [source acknowledgments](NOTICE.md).

Most detailed technical documentation is currently in Russian.

## Quick start on a regular computer

```bash
python3 -m unittest discover -s tests -v
```

The initial release contained a teaching model and tests, not a ready-to-use speaker installer. Source code and verified ARM artifacts were added later. Availability of an artifact on GitHub does not by itself establish successful installation on a physical Mini 2. Consult the current status for the tested configuration.

## Acknowledgments

- [Yandex Station Mini 2 Toolkit](https://github.com/c1osed1/yandex-station-mini2-toolkit): device research.
- [HackAlice](https://hackalice.me/): community documentation.
- [Pulsar](https://github.com/Morvex885/pulsar): audio frontend and dialogue state architecture.
- [XiaoZhi ESP32](https://github.com/78/xiaozhi-esp32): the existing voice-assistant ecosystem.

Jacob is an independent experimental research project, not an official product of Yandex or XiaoZhi. References do not imply permission to redistribute third-party source code. A project license has not yet been selected.

<p align="center">🩷 Serious engineering, pink aesthetics. 🩷</p>
