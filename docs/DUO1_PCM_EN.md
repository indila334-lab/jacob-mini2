# Jacob goes silent after Alice plays music

[Phone setup](DUO1_PHONE_GUIDE_EN.md) · [Persistent Duo1](DUO1_KEEP_EN.md) · [Русский](DUO1_PCM.md) · [Source and SHA-256](https://github.com/indila334-lab/jacob-mini2/tree/725419b22963950f5f2eaf83d7afec258ee25362/natural/duo1-pcm)

On the test Mini 2, Alice could speak after music stopped. Jacob received 960–1020 ms of audio from XiaoZhi but confirmed **0 ms** of playback. The original `PCM_OPEN` could mean a refusal before opening ALSA. Duo1 PCM also tries the default output when it is idle in `PREPARED`. It skips active `RUNNING` playback. Leave Alice and ALSA settings alone.

Already see `SELECTED=PCM BOOT=NEXT_BOOT`? Skip to [status](#status). If PCM is already speaking from RAM, keep it running and check [upgrade requirements](#keep).

## 1. Test in RAM

Use your own prepared Mini 2 on `0.369.1.46.4778262943.20261013.299`, working SSH and [your own XiaoZhi settings](DUO1_PHONE_GUIDE_EN.md). This download includes the player. It goes directly to your Termux home and leaves existing files intact.

```sh
cd ~ && python -IB -c 'import hashlib,pathlib,sys,urllib.request as u
p=pathlib.Path("Jacob-Duo1-PCM-RAM.zip")
if p.is_symlink(): sys.exit("PATH_ERROR")
b=p.read_bytes() if p.exists() else u.urlopen("https://raw.githubusercontent.com/indila334-lab/jacob-mini2/725419b22963950f5f2eaf83d7afec258ee25362/natural/termux/"+p.name,timeout=90).read()
if hashlib.sha256(b).hexdigest()!="94261101795f2de754e51a0e4794c9c05e16166e54ddb79c452aba3ea0fc9ca9": sys.exit("SHA256_ERROR")
if not p.exists():
 with p.open("xb") as f: f.write(b)
if p.read_bytes()!=b: sys.exit("READBACK_ERROR")
print(p.name,"ZIP_OK")'
```

Continue only after `ZIP_OK`. Stop on `SHA256_ERROR`.

```sh
python -IB ~/Jacob-Duo1-PCM-RAM.zip --prepare
```

Expect this exact result.

```text
RAM_KIT_VERIFIED files=6 sha256=c32f8f79b6c80133b9b1b5064c96f91d68a36dca1f9a1fb4b72e29ae9d4fe8dd
```

If Jacob is running, check the [original session](DUO1_PHONE_GUIDE_EN.md) first. Wait until it ends or deliberately end your own earlier trial. Start only when there is no other instance.

```sh
python -IB ~/Jacob-Duo1-PCM-RAM.zip --trial
```

Ask Alice to stop music. Say “Джейкоб”, listen for two notes, ask a question and check the whole reply by ear. Check Alice too. The test device reported `CLOSED_OK` and `PREPARED_OK` for the cue and confirmed 6,180 of 6,180 ms for one reply. `PCM_CHECK_RUNNING` and `PCM_CHECK_QUEUED` indicate a busy output. `PCM_ALSA_OPEN_…` identifies an actual open failure. On `DUO_BUSY`, leave the lock intact.

**Q then Enter** closes the monitor. Skip Q if you see `~ $`. **Ctrl+C** stops the trial. Jacob can keep talking without Termux and needs internet for XiaoZhi. A RAM-only session ends on power loss.

<a id="keep"></a>

## 2. Select PCM for the next boot

This upgrade requires the [original Duo1 saved with Keep1b and enabled with DuoBoot](DUO1_KEEP_EN.md), a working PCM trial from step 1, the same Termux kit, key, address and unchanged XiaoZhi settings, and an already writable UBIFS root. If the original installation is missing, stay in RAM. Do not run Keep1b against PCM.

```sh
cd ~ && python -IB -c 'import hashlib,pathlib,sys,urllib.request as u
p=pathlib.Path("Jacob-PCM-Keep.zip")
if p.is_symlink(): sys.exit("PATH_ERROR")
b=p.read_bytes() if p.exists() else u.urlopen("https://raw.githubusercontent.com/indila334-lab/jacob-mini2/725419b22963950f5f2eaf83d7afec258ee25362/natural/termux/"+p.name,timeout=90).read()
if hashlib.sha256(b).hexdigest()!="9ea1ad3b06dc6e1daf5be127e2a3c21c9468d4e08afa04f7084189939b0b0abf": sys.exit("SHA256_ERROR")
if not p.exists():
 with p.open("xb") as f: f.write(b)
if p.read_bytes()!=b: sys.exit("READBACK_ERROR")
print(p.name,"ZIP_OK")'
```

Only after `ZIP_OK`, use the following command to save PCM and switch the next boot without interrupting the session.

```sh
python -IB ~/Jacob-PCM-Keep.zip --install
```

Example from the test Mini 2. Storage figures will vary.

```text
ORIGINAL=VERIFIED
LIVE=PCM FREE_KIB=6932 NEED_KIB=6564
PCM=VERIFIED
SELECTED=PCM BOOT=NEXT_BOOT FREE_KIB=3456
LIVE=SAME_PROCESS ALICE=UP
```

The original stays under `/jacob-duo1`, PCM under `/jacob-duo1/pcm-v1`. Both share the player, conversation script and private configuration. Keep the original folder intact and private. The estimate includes a 2,048 KiB reserve. `KEEP_STOP=SPACE` means no write began. On other failures keep the code, check status and avoid cleanup.

<a id="status"></a>

## 3. Check the selection

Use this read-only command instead of the original DuoBoot tool after upgrading.

```sh
python -IB ~/Jacob-PCM-Keep.zip --status
```

`SELECTED=PCM` identifies the selected version. `NEXT_BOOT` confirms permission for the next boot. `ENABLED` indicates permission on a different boot. Neither proves a running process. **Startup after a physical power cycle is unverified. Do not reboot for this test.** At the next planned power-up check both voices before any manual launch.

<details>
<summary>Optional rollback or disablement</summary>

Choose one action. Both leave the current process running.

Select the previous Duo1 for future startup. Expect `SELECTED=DUO1`. The previous audio issue may return.

```sh
python -IB ~/Jacob-PCM-Keep.zip --rollback
```

Block future startup for both versions. Expect `BOOT=BLOCKED`. There is no automatic unblock. Skip this for a normal rollback.

```sh
python -IB ~/Jacob-PCM-Keep.zip --disable
```

</details>
