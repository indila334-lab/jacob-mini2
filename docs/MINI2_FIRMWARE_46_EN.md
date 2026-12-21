# 🌙 Mini 2 firmware .46: compatibility and what a reset does

[🇷🇺 Русский](MINI2_FIRMWARE_46.md) · 🇬🇧 English

**Duo1 was verified on a red Yandex Station Mini 2 running `0.369.1.46.4778262943.20261013.299`.** This is a compatibility requirement, not a reason to reset a working speaker.

## 1. What happened on the project speaker

- The full .46 firmware version was already present when Duo1 ran successfully. The local check confirmed the whole version string.
- During Alice's December reconfiguration, the owner reported that .46 remained installed but the temporary experimental builds were lost. That observation does **not** show that a reset installs .46 or that it will preserve it on another speaker.
- On the verified .46 setup, stock Alice switched lights and Duo1 answered by voice. See the [project status (Russian)](CURRENT_STATE.md).

## 2. Check the installed version

1. Confirm that your model is **Yandex Station Mini 2**.
2. If you **already have** a working administrative terminal session on your own speaker, run this read-only command inside that session:

   ```sh
   cat /system/vendor/quasar/version_full
   ```

3. Compare the entire output with `0.369.1.46.4778262943.20261013.299`. If it matches, do not reset. See the [Duo1 prerequisites and steps](DUO1_PHONE_GUIDE_EN.md#1-what-must-already-be-in-place).
4. If it differs or you cannot verify it, **do not run this build**. Yandex does not document a supported Mini 2 option for selecting an old firmware version. Its public version-viewing instructions describe models with their own video interface, not the Mini 2. [Yandex firmware help (Russian)](https://alice.yandex.ru/support/ru/station/settings/update.html).

## 3. Reconfiguration, factory reset and downgrade are different

| Action | When to use it | What it means for .46 |
| --- | --- | --- |
| [Reconfigure or change Wi-Fi](https://alice.yandex.ru/support/ru/station/settings/change-wifi-mini2) | Alice asks to reconnect or you need to change the network. | Does not select a firmware version. |
| [Factory reset](https://alice.yandex.ru/support/ru/station/settings/reset-mini2) | You intend to clear the speaker's settings. Yandex's documented flow includes activation and an update afterwards. | Does not select an older version or guarantee keeping .46. |
| Install older firmware | A separate operation, not a factory reset. | The project does not publish a .46 firmware image or installer. Do not reset a working speaker for Duo1. |

Before a deliberate reset, keep the phone kit and your own XiaoZhi configuration separately so they can be recovered. Do not publish credentials or device backups.

[← Back to the README](../README_EN.md) · [Run Alice and Jacob together](DUO1_PHONE_GUIDE_EN.md)
