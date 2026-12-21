# 🌸 Alice + Jacob on a Mini 2: start from your phone

[🇷🇺 Русский](DUO1_PHONE_GUIDE.md) · 🇬🇧 English

**Jacob silent after Alice plays music?** [Check playback and upgrade to Duo1 PCM](DUO1_PCM_EN.md). Skip installation if you already see `SELECTED=PCM BOOT=NEXT_BOOT`.

**What you get:** Alice controls the smart home and Jacob, powered by XiaoZhi, handles voice conversations on the same speaker. This is **Duo1**. It does not hand smart-home control over to Jacob.

> [!IMPORTANT]
> **This guide covers launching Duo1 after preparation.** For a new Mini 2, follow the [complete setup path](INSTALL_FROM_ZERO.md), including [key-only SSH from your phone](SSH_FROM_PC_TO_TERMUX.md) and [first-time XiaoZhi binding](XIAOZHI_FIRST_BIND.md) (these onboarding steps are in Russian). An empty Termux can download the application files using step 1.3. Other firmware versions have not been tested with Duo1.

**No XiaoZhi cube is required.** Jacob runs on the Mini 2 and connects directly to a separate agent. Alice handles home controls and music. If Jacob already responds, go to [the listening test](#check). For a clean phone, read the prerequisites then go to [quick setup](#termux).

## 1. What must already be in place

### 1.1. On the speaker: what “already prepared” means

1. **Exact version:** Yandex Station Mini 2 running firmware `0.369.1.46.4778262943.20261013.299`. The launcher checks the whole version string. Other versions have not been verified.
2. **Stock Alice works:** she responds and switches a light before Jacob starts. The stock audio and Alice processes (`maind` and `quasar_launcher2`) are already running. The mic is unmuted and the speaker plays Alice's response.
3. **Existing administrative SSH connection from this phone:** Termux can already connect to your speaker using your own key, with host-key verification. This guide uses that connection; it does not create access or change access settings.
4. **No competing Jacob trial is holding the audio input.** If Duo1 already answers, do not start a second copy. Go to step 4.
5. **Working temporary storage:** `/dev/shm` is already an executable `tmpfs`. This build needs at least **9,572 KiB** free there and **25,572 KiB** of available RAM. The launcher checks both. The trial does **not** require writing to the system partition, a persistent install or autostart.
6. **The speaker is online and can reach XiaoZhi.** Termux prepares and starts the kit; Jacob handles the conversation on the speaker.

### How XiaoZhi connects

```mermaid
flowchart TD
  A["Mini 2 · two assistants"] --> B["Alice"]
  A --> C["Jacob · Duo1"]
  B --> D["Lights and music"]
  C <-->|"Voice over the internet"| E["Your XiaoZhi agent · Devices (1)"]
  F["Termux · setup and launch"] -.-> C
```

1. Open [Agents](https://xiaozhi.me/console/agents) in your own account. For a new compatible client choose **Add Device**, enter the code supplied by the client and check **Devices** under the intended agent. Leave an existing binding in place. The [official binding guide](https://docs.xiaozhi.me/en/getting-started/wifi-and-binding.html) uses an ESP32 example. Its flashing instructions do not apply to a Mini 2.
2. **Configure** controls the role, language, voice and available model. **The wake name «Джейкоб» (Jacob) is recognized locally by an embedded trained speech model**, not by a name setting in XiaoZhi Console. The released Duo1 already knows this name. Choosing a different wake word requires training and rebuilding the client, not just changing a text field. [Our wake detector model and tests (Russian)](https://github.com/indila334-lab/jacob-mini2/blob/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/wake/README.md). **History** lists conversations. **Devices (1)** means one binding, even when offline.
3. **First-use limit.** Duo1 needs settings already issued to a client you own. It cannot request a pairing code, register a new device or extract a token from the console. With just an account you can prepare the software, but conversation requires supported activation and access to your client's settings. We have not verified first-time binding on a blank account. [GitHub verification](https://docs.xiaozhi.me/en/console/github-verification.html) concerns account benefits. Keep the repository separate. Never copy someone else's identifiers or use an MCP endpoint as the voice WebSocket.

<details>
<summary>1.2. Existing House 3 cache — contents and checks</summary>

### 1.2. On the phone: what a “saved House 3 copy” means

You need **Android, Termux, Python 3** and a working **XiaoZhi client configuration of your own**. The client configuration is separate from the kit. Do not post it in GitHub, chats or logs.

The **House 3 copy** is not a downloaded ZIP, a log archive or a previous session in the speaker's RAM. It is the local kit saved by the earlier launcher in Termux. Duo1 uses it as a base for phone-side assembly. **House 3 does not need to be running on the speaker.**

Exact location for this version; each indentation below is a subdirectory:

```text
~/jacob-working/natural/ram/kits/
  320a3c5668a6faff8cdc3bb2e7ff4daa59eb494ffec6321c09c3a9eb75642f30/
    0375b1756987ca4a14fd06a67ea80e12b8f50f434306c7397ca1a60ce1586ee6/
```

Use the [House 3 base manifest](https://github.com/indila334-lab/jacob-mini2/blob/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/house3-ram-release.json):

| Saved kit file | Purpose |
| --- | --- |
| `agent` · 8,716,412 bytes | **Required.** Duo1 verifies the original House 3 binary and applies the binary difference on the phone. |
| `pcm-output-armhf` · 875,164 bytes | **Required.** Duo1 reuses this speech player unchanged and verifies its checksum. |
| `house.sh` · 4,045 bytes | House 3 controller. Part of the old copy; Duo1 supplies its own controller in the ZIP. |
| `SHA256SUMS` · 230 bytes | Speaker file inventory. Duo1 generates its own. |
| `install.py` | Saved House 3 launcher. Duo1 does not run it again. |
| `PHONE.sha256` | Phone-copy inventory. Duo1 separately checks the two files it reuses. |

**Verify the two required files** (read-only; it sends nothing to the speaker):

```sh
base="$HOME/jacob-working/natural/ram/kits"
release="320a3c5668a6faff8cdc3bb2e7ff4daa59eb494ffec6321c09c3a9eb75642f30"
installer="0375b1756987ca4a14fd06a67ea80e12b8f50f434306c7397ca1a60ce1586ee6"
cd "$base/$release/$installer" && sha256sum -c <<'SUMS'
5abeffe56adc339d184794b96537acfe40893030b2849f103098cf5cfa8e0dd7  agent
0948f9ffda5ca75d44a4d9a4ce410abdbe6f68653a20dab750f38da12a30267c  pcm-output-armhf
SUMS
```

Expect `agent: OK` and `pcm-output-armhf: OK`. If the directory or files are missing, or a checksum differs, do not proceed. The Duo1 ZIP cannot build the missing base from scratch; a ZIP in Downloads is not a substitute.

</details>

<a id="termux"></a>

### 1.3. Starting with an empty Termux

Copy one block at a time. Stop on any error. If you have an existing `~/duo1-setup.py`, back it up before downloading. Work in the Termux home directory. Omit the shell prompt.

```sh
pkg install python openssh curl coreutils
```

```sh
cd "$HOME" &&
curl -fsSL https://raw.githubusercontent.com/indila334-lab/jacob-mini2/f07cfe387f8f24656661693ec6453429d2cab09c/tools/prepare_duo1_phone.py -o duo1-setup.py &&
printf '%s  %s\n' b1cab13366d7dba4cc8d2dc856792e1c2f66cdca56cf50b45743d7b6840e51e0 duo1-setup.py | sha256sum -c - &&
python -IB duo1-setup.py --download
```

The [helper](https://github.com/indila334-lab/jacob-mini2/blob/f07cfe387f8f24656661693ec6453429d2cab09c/tools/prepare_duo1_phone.py) verifies House 3, the [exact player](../duo1/README.md) and Duo1 against SHA-256. It builds the phone cache without running House 3 and saves `~/Jacob-Duo1-RAM.zip`. Expect `HOUSE3_ARCHIVE_OK`, `HOUSE3_PHONE_CACHE_OK`, `DUO1_ZIP_OK`. Nothing goes to the speaker.

## 2. Your own settings

**SSH.** Use your working key at `~/alice-mini2-phone` with permissions `600`. OpenSSH must already trust the verified host key for port 2222. Duo1 asks for the local IPv4 address if none was saved. The launcher uses BatchMode. Keep host key checking enabled.

**XiaoZhi.** Skip this step if both settings files already exist. Otherwise use this offline prompt with hidden input. Supply four values for the same client in order — MAC, UUID, WebSocket URL (`wss://…`), Token. Keep them out of your command history.

```sh
python -IB ~/duo1-setup.py --configure
```

After `LOCAL_CONFIG_CREATED`, the home directory contains `xiaozhi_test.json` (mac, uuid) and `xiaozhi_response.json` (websocket.url, websocket.token) with permissions `600`. This does not check cloud access. Existing files are left untouched. Keep these files, your SSH key and `jacob-working` private.

[Duo1 · SHA-256](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/duo1-ram-release.json) · [WebSocket](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/cloud.go) · [PCM](../duo1/README.md)

## 3. Prepare the kit on your phone, then start the trial

First assemble and verify the full kit **on the phone**, without starting Jacob on the speaker:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --prepare
```

Compare the complete line. We verified this step with a fresh home directory and dummy settings, without SSH or cloud access.

```text
RAM_KIT_VERIFIED files=6 sha256=4c566c499d80d7f1be6111453a81d91751b09f077be506f14052140d1a6f1705
```

Only after preparation succeeds, start one trial:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --trial
```

Wait for confirmation that Duo has started from RAM and is ready to listen. The trial does **not** configure autostart or replace Alice's normal features.

<a id="check"></a>

## 4. Check that both assistants work

1. **Jacob:** say «Джейкоб» (Jacob) as a separate wake word. When audio output is available, a **two-note readiness chime (265 ms)** plays. Ask the question after the chime. Jacob's spoken reply uses the **voice you selected in XiaoZhi Console → Configure**, not a separately synthesized Jacob voice. Later turns use a **short single-note cue (158 ms)**. A busy output device can prevent the chime. See [the full cue and first-word sequence (Russian)](DUO1_SOUND_AND_VOICE.md).
2. **Return to wake-name standby:** say «Заверши разговор» (end the conversation) or leave 30 seconds of silence. This ends the exchange without stopping Jacob.
3. **Alice:** ask Alice to turn on a known light. Check the light itself, not just the spoken response.
4. **Close the monitor:** press `Q`, then Enter in Termux. Call Jacob again. In the verified session, Jacob also kept answering after Termux was closed.

> After activation, question audio goes to XiaoZhi. Use a neutral question with no personal information for the test.

### Troubleshooting

| Symptom | Action |
| --- | --- |
| `SHA-256 mismatch` or `FAILED` | Stop and check the file and source. A conflicting cached copy is preserved. |
| XiaoZhi error during `--prepare` | Check both JSON files locally and the `wss://` URL. This step works offline. |
| SSH 255 or lost terminal | Reconnect to the same network and use `--status` first. With `ACTIVE ALICE_UP`, use `--resume` to reattach the monitor. |
| History shows an answer but no sound | Compare received duration and player acknowledgement. Matching durations alone do not prove audibility. |

**Persistent installation** has a [separate guide](DUO1_KEEP_EN.md). To preserve this session for that step, leave the monitor with Q and Enter and keep Jacob running.

## 5. Check status or end the trial

If you closed the monitor and want to check the existing session:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --status
```

To stop **Jacob**, rather than simply close the monitor, press Ctrl+C while the trial screen is open. If you already closed it, run:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --stop
```

Verify that Alice still responds and controls the light. Do not restart the speaker to end the trial.

## What survives power-off

**On the speaker.** The RAM trial transfers four files: `agent` (8,716,412 bytes, dialogue and wake word), `pcm-output-armhf` (875,164 bytes, playback), `house.sh` (4,037 bytes, the Duo1 launcher) and `SHA256SUMS` (inventory). The launcher passes your own XiaoZhi configuration separately. Alice and her settings are not replaced.

**The verified persistent copy on the original speaker** lives in `/jacob-duo1`: `agent.gz`, `pcm-output-armhf.gz`, `house.sh.gz`, `SHA256SUMS.gz`, private `client.json`, `restore.sh` and `LOCAL.sha256`. This is a separate step after a live trial, not a directory to copy from another owner's device. [Keep1b report and storage figures (Russian)](https://github.com/indila334-lab/jacob-mini2/blob/6a41e51eb3be506ee2fa02a45f8a815fe25bbf41/natural/keep/README.md).

The trial runs from **RAM**. The kit remains on your phone, but the running process exits when the speaker powers off. A [persistent copy](https://github.com/indila334-lab/jacob-mini2/blob/6a41e51eb3be506ee2fa02a45f8a815fe25bbf41/natural/keep/README.md) and autostart registration were confirmed separately on the project speaker. **Actual startup after a reboot has not been verified**, so it is outside this guide.

[Current status and evidence (Russian)](CURRENT_STATE.md) · [Back to the README](../README_EN.md)


<details>
<summary>Reference · manual alternative to --download</summary>

This route assumes existing settings or a separate step 2. For --configure, use prepare_duo1_phone.py in place of duo1-setup.py.

1. **Install the tools, download the base and verify it.** Run this on the phone. These downloads write to the named files in the Termux home directory; back up existing files of the same name first.

```sh
pkg install python openssh curl coreutils
cd "$HOME" && curl -fL -o Jacob-House3-RAM.zip \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/termux/Jacob-House3-RAM.zip &&
curl -fL -o prepare_duo1_phone.py \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/f07cfe387f8f24656661693ec6453429d2cab09c/tools/prepare_duo1_phone.py &&
printf '%s  %s\n' b1cab13366d7dba4cc8d2dc856792e1c2f66cdca56cf50b45743d7b6840e51e0 prepare_duo1_phone.py | sha256sum -c - &&
python -IB prepare_duo1_phone.py Jacob-House3-RAM.zip --check-base
```

`HOUSE3_ARCHIVE_OK` verifies the ZIP and its embedded `agent` and `house.sh`. The [verification utility](https://github.com/indila334-lab/jacob-mini2/blob/f07cfe387f8f24656661693ec6453429d2cab09c/tools/prepare_duo1_phone.py) reads the archive without executing its contents or contacting the speaker.

2. **Download the exact player and assemble the House 3 phone cache.** The [published binary and source](https://github.com/indila334-lab/jacob-mini2/blob/f07cfe387f8f24656661693ec6453429d2cab09c/duo1/README.md) correspond to the exact player used by the project. If a file of that name already exists in your home directory, save it elsewhere first.

```sh
cd "$HOME" && curl -fL -o pcm-output-armhf \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/7263572fb73c726a543a79ada64a4c512a6c2ae2/duo1/pcm-output-armhf &&
python -IB prepare_duo1_phone.py Jacob-House3-RAM.zip --player "$HOME/pcm-output-armhf"
```

Expect `HOUSE3_PHONE_CACHE_OK`. The utility verifies SHA-256, creates only a local House 3 cache, and does not overwrite a different existing copy. This route was verified in an empty home directory using the files from GitHub: Duo1 `--prepare` then verified all six files. This did not test a live start on a second speaker.

3. **Duo1 ZIP**

```sh
cd "$HOME" && curl -fL -o Jacob-Duo1-RAM.zip \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/termux/Jacob-Duo1-RAM.zip &&
printf '%s  %s\n' b690bd9bd5e954fcbcd60af42d98ff54e24fd27bd2821f599e7a3ab2dab489bd Jacob-Duo1-RAM.zip | sha256sum -c -
```

</details>
