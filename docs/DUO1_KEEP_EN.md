# Duo1 after a successful conversation

[Phone setup](DUO1_PHONE_GUIDE_EN.md) · [Русский](DUO1_KEEP.md)

**Already upgraded to PCM?** [Use the PCM status and rollback commands](DUO1_PCM_EN.md#status). The steps below cover the original Duo1 only. See the [PCM upgrade path](DUO1_PCM_EN.md#keep).

The original Mini 2 confirmed a persistent copy and **BOOT=NEXT_BOOT**. Startup after a real power cycle remains unverified. If the original Duo1 is already registered and you have not switched to PCM, go directly to section 3. Do not reboot a working speaker to test this.

## 1. Prerequisites and phone tools

For your own prepared Mini 2 only, with exact version `0.369.1.46.4778262943.20261013.299`, existing administrative SSH access and an already writable UBIFS root. Leave the verified Duo1 session running. Use Q and Enter to leave the monitor. Keep the same phone, home directory, key, XiaoZhi files and session record. Stop if anything is missing. Do not clear storage to make space.

The [helper in section 1.3](DUO1_PHONE_GUIDE_EN.md#termux) downloads and verifies both tools on the phone. For manual setup, first use the helper download block in that section.

```sh
python -IB ~/duo1-setup.py --keep-tools
```

Expect `KEEP_TOOLS_VERIFIED`. Leave conflicting files intact. Keep1b and DuoBoot read the address from `~/jacob-r4diag/r4diag-phone.sh`. **Only if this file is absent**, enter the local IPv4 of your own speaker. This saves one comment with the address, no commands, executable permissions or passwords. No R4diag run is needed.

```sh
python -IB ~/duo1-setup.py --address
```

## 2. Save the copy, then decide on autostart

**Persistent write.** The next command creates a dedicated `/jacob-duo1` directory on the speaker with four compressed Duo1 files, `restore.sh`, `LOCAL.sha256` and private `client.json`. This last file grants XiaoZhi access. Never share the directory. The original plan required 10,624 KiB including reserves. Check `PLAN_KIB` on your own speaker.

```sh
python -IB ~/Jacob-Keep1b.zip
```

Continue only with `COPY=VERIFIED` and `FILES=7 SHA256=OK RAW_DUO1=OK BOOT=DISABLED LIVE=DUO1`. Investigate any `KEEP_STOP`. Leave firmware and system partition permissions unchanged.

**Only if you want automatic startup.** DuoBoot checks the stock startup dispatcher, the veto and the active process. It registers a separate `/etc/init.d/S99zzjacob` and keeps the permission in the Duo1 directory. Alice's scripts remain unchanged. No second instance starts in this boot.

```sh
python -IB ~/Jacob-DuoBoot.zip --enable
```

## 3. Read permission

```sh
python -IB ~/Jacob-DuoBoot.zip --status
```

| Output | Meaning |
| --- | --- |
| `BOOT=NEXT_BOOT` | Permission confirmed for a subsequent boot. No further action now. |
| `BOOT=ENABLED` | Boot has changed. Check Jacob's voice and Alice's lighting separately. |
| `BOOT=BLOCKED` | Owner veto active. Repeating `--enable` leaves it in place. |
| `BOOT=DISABLED` or `BOOT=UNREGISTERED` | Missing permission or service entry. |
| `KEEP_STOP=STATUS` | Early ZIP report parsing error. Read `--status` separately before taking any action. |

Future startup creates a fresh RAM session. The Duo1 trial ZIP's status command tracks the previous phone-launched session only.

## 4. Only to block future starts

With writable storage, this creates `DISABLED`. The current session continues and the copy stays in place. Expect `BOOT=BLOCKED`. This version has no automatic veto removal.

```sh
python -IB ~/Jacob-DuoBoot.zip --disable
python -IB ~/Jacob-DuoBoot.zip --status
```

[Storage plan](https://github.com/indila334-lab/jacob-mini2/blob/755c3196b30a90c6a31f067b85a7a1e1ced46036/natural/keep/stage.py) · [Management](https://github.com/indila334-lab/jacob-mini2/blob/d40bcb5b9def70c66a751ceef9fd5f6879b79ba2/natural/keep/boot.py) · [Status](CURRENT_STATE.md)
