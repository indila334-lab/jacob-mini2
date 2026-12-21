# 🌸 Alice + Jacob on a Mini 2: start from your phone

[🇷🇺 Русский](DUO1_PHONE_GUIDE.md) · 🇬🇧 English

**What you get:** Alice controls the smart home and Jacob, powered by XiaoZhi, handles voice conversations on the same speaker. This is **Duo1**. It does not hand smart-home control over to Jacob.

> [!IMPORTANT]
> This guide assumes an **already prepared** Mini 2 and a saved working kit on the phone. It is not a standalone installer for a factory-stock speaker or a clean Termux setup. Do not change firmware or access settings to try these steps.

## 1. Check the prerequisites

| You need | Why |
| --- | --- |
| Yandex Station Mini 2 running `0.369.1.46.4778262943.20261013.299` | This is the exact version tested with Duo1. Other versions have not been verified. |
| Alice already working | Check that Alice responds and controls a light before starting. Keep Alice running. |
| Android with Termux and Python 3, plus an existing admin-configured connection to your own speaker | The phone prepares and starts the kit. The connection must already work. No PC or Codex is needed for this route. |
| A verified House 3 copy **already in the project's Termux storage** | Duo1 is a small update package. It uses and verifies the local program and audio player. Downloading the House 3 ZIP to Downloads is not enough. See the [required base manifest](https://github.com/indila334-lab/jacob-mini2/blob/75978c8c76a1bc95484caba72ecf34ad80a539a2/natural/house3-ram-release.json). |
| Your working XiaoZhi configuration on the phone and an internet connection | Duo1 uses the XiaoZhi cloud for conversations. Keep your own credentials and backups out of GitHub. |

If any prerequisite is missing, stop there. This guide does not ask you to change the firmware, delete files or run old experiments. If **Duo1 is already running**, skip to step 4 rather than starting another copy.

## 2. Download and verify Duo1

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

The trial runs from **RAM**. The kit remains on your phone, but the running process exits when the speaker powers off. A [persistent copy](https://github.com/indila334-lab/jacob-mini2/blob/6a41e51eb3be506ee2fa02a45f8a815fe25bbf41/natural/keep/README.md) and autostart registration were confirmed separately on the project speaker. **Actual startup after a reboot has not been verified**, so it is outside this guide.

[Current status and evidence (Russian)](CURRENT_STATE.md) · [Back to the README](../README_EN.md)
