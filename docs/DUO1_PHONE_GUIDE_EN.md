# 🌸 Alice + Jacob on a Mini 2: start from your phone

[🇷🇺 Русский](DUO1_PHONE_GUIDE.md) · 🇬🇧 English

**What you get:** Alice controls the smart home and Jacob, powered by XiaoZhi, handles voice conversations on the same speaker. This is **Duo1**. It does not hand smart-home control over to Jacob.

> [!IMPORTANT]
> **This guide covers launching Duo1 after preparing a Mini 2.** A new speaker first needs the compatible [.46 firmware](MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md) and your own administrative SSH access from the phone; this guide does not establish SSH access. If Termux is empty, step 1.3 assembles the required phone files. Other firmware versions have not been tested with Duo1.

## 1. What must already be in place

### 1.1. On the speaker: what “already prepared” means

1. **Exact version:** Yandex Station Mini 2 running firmware `0.369.1.46.4778262943.20261013.299`. The launcher checks the whole version string. Other versions have not been verified.
2. **Stock Alice works:** she responds and switches a light before Jacob starts. The stock audio and Alice processes (`maind` and `quasar_launcher2`) are already running. The mic is unmuted and the speaker plays Alice's response.
3. **Existing administrative SSH connection from this phone:** Termux can already connect to your speaker using your own key, with host-key verification. This guide uses that connection; it does not create access or change access settings.
4. **No competing Jacob trial is holding the audio input.** If Duo1 already answers, do not start a second copy. Go to step 4.
5. **Working temporary storage:** `/dev/shm` is already an executable `tmpfs`. This build needs at least **9,572 KiB** free there and **25,572 KiB** of available RAM. The launcher checks both. The trial does **not** require writing to the system partition, a persistent install or autostart.
6. **The speaker is online and can reach XiaoZhi.** Termux prepares and starts the kit; Jacob handles the conversation on the speaker.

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

### 1.3. Starting with an empty Termux: the exact sequence

1. **Install the tools, download the base and verify it.** Run this on the phone. These downloads write to the named files in the Termux home directory; back up existing files of the same name first.

```sh
pkg install python openssh curl coreutils
cd "$HOME" && curl -fL -o Jacob-House3-RAM.zip \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/termux/Jacob-House3-RAM.zip &&
curl -fL -o prepare_duo1_phone.py \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/3e17ca31bf3a1ef09f0a69a2dbcf222efe5170c2/tools/prepare_duo1_phone.py &&
python -IB prepare_duo1_phone.py Jacob-House3-RAM.zip --check-base
```

`HOUSE3_ARCHIVE_OK` verifies the ZIP and its embedded `agent` and `house.sh`. The [verification utility](https://github.com/indila334-lab/jacob-mini2/blob/3e17ca31bf3a1ef09f0a69a2dbcf222efe5170c2/tools/prepare_duo1_phone.py) reads the archive without executing its contents or contacting the speaker.

2. **Download the exact player and assemble the House 3 phone cache.** The [published binary and source](https://github.com/indila334-lab/jacob-mini2/blob/7263572fb73c726a543a79ada64a4c512a6c2ae2/duo1/README.md) correspond to the exact player used by the project. If a file of that name already exists in your home directory, save it elsewhere first.

```sh
cd "$HOME" && curl -fL -o pcm-output-armhf \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/7263572fb73c726a543a79ada64a4c512a6c2ae2/duo1/pcm-output-armhf &&
python -IB prepare_duo1_phone.py Jacob-House3-RAM.zip --player "$HOME/pcm-output-armhf"
```

Expect `HOUSE3_PHONE_CACHE_OK`. The utility verifies SHA-256, creates only a local House 3 cache, and does not overwrite a different existing copy. This route was verified in an empty home directory using the files from GitHub: Duo1 `--prepare` then verified all six files. This did not test a live start on a second speaker.

3. **Use your own local configuration.** Keep the key for your already established Mini 2 connection as `~/alice-mini2-phone` with mode `600`. This build uses `root` on port `2222` and strict host-key checking. The verified host key for your own speaker must already be saved in OpenSSH. On a clean phone the launcher prompts for the speaker's local IPv4 address. For XiaoZhi, put these files with data from **your own** provisioned client in the home directory:

```text
xiaozhi_test.json      {"mac":"<your value>","uuid":"<your value>"}
xiaozhi_response.json  {"websocket":{"url":"wss://<your endpoint>","token":"<your token>"}}
```

These are schemas, not credentials. Do not overwrite working files. Restrict access with `chmod 600 ~/xiaozhi_test.json ~/xiaozhi_response.json`. Do not reuse someone else's token or send the files to GitHub or chat. Obtaining administrative access or changing firmware is outside this guide.

4. **Download and verify the exact Duo1 ZIP.** This is the command-line equivalent of step 2; if you verify it here, you do not need to repeat that step.

```sh
cd "$HOME" && curl -fL -o Jacob-Duo1-RAM.zip \
  https://raw.githubusercontent.com/indila334-lab/jacob-mini2/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/termux/Jacob-Duo1-RAM.zip &&
printf '%s  %s\n' b690bd9bd5e954fcbcd60af42d98ff54e24fd27bd2821f599e7a3ab2dab489bd Jacob-Duo1-RAM.zip | sha256sum -c -
```

Then run `--prepare` followed by `--trial` from step 3. Preparation runs only on the phone. The trial launcher copies the files itself; you do not paste code into system directories on the speaker.

## 2. Download and verify Duo1

### Public downloads

- [Jacob-Duo1-RAM.zip](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/termux/Jacob-Duo1-RAM.zip) — the runnable Duo1 package. Use the public ZIP with your own local configuration.
- [Jacob-House3-RAM.zip](https://github.com/indila334-lab/jacob-mini2/blob/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/termux/Jacob-House3-RAM.zip) — the source archive for the required saved base. Downloading it **does not create** the prepared copy in Termux; use step 1.2 to check the two files. Do not start House 3 for this trial.

Do not package personal passwords, SSH keys, or the owner's XiaoZhi configuration. Use your own credentials and keep them local. See the [separate firmware guide](MINI2_FIRMWARE_46_EN.md) for the exact tested version.

Open [Jacob-Duo1-RAM.zip](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/termux/Jacob-Duo1-RAM.zip), choose **Download raw file**, and put it in your Termux home directory under the same name (`~/` in the commands below). Leave the ZIP intact: Python runs it directly.

```sh
sha256sum ~/Jacob-Duo1-RAM.zip
```

The first value should match the [Duo1 manifest](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/duo1-ram-release.json):

```text
b690bd9bd5e954fcbcd60af42d98ff54e24fd27bd2821f599e7a3ab2dab489bd
```

If it does not match, do not run the file.

## 3. Prepare the kit on your phone, then start the trial

First assemble and verify the full kit **on the phone**, without starting Jacob on the speaker:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --prepare
```

Only after preparation succeeds, start one trial:

```sh
python -IB ~/Jacob-Duo1-RAM.zip --trial
```

Wait for confirmation that Duo has started from RAM and is ready to listen. The trial does **not** configure autostart or replace Alice's normal features.

## 4. Check that both assistants work

1. **Jacob:** say «Джейкоб» (Jacob). Wait for the cue, ask a short question, and listen until the answer ends. Ask a follow-up without repeating the wake name while the conversation is open.
2. **Return to wake-name standby:** say «Заверши разговор» (end the conversation) or leave 30 seconds of silence. This ends the exchange without stopping Jacob.
3. **Alice:** ask Alice to turn on a known light. Check the light itself, not just the spoken response.
4. **Close the monitor:** press `Q`, then Enter in Termux. Call Jacob again. In the verified session, Jacob also kept answering after Termux was closed.

> After activation, question audio goes to XiaoZhi. Use a neutral question with no personal information for the test.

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
