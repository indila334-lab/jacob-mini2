# Duo1 · pcm-output-armhf

[Инструкция для Termux](../docs/DUO1_PHONE_GUIDE.md) · [English guide](../docs/DUO1_PHONE_GUIDE_EN.md) · [SHA256SUMS](SHA256SUMS)

Проигрыватель получает PCM со стандартного ввода и выводит его через ALSA на Mini 2. Формат S16_LE, стерео, 48 кГц. Начальный буфер до 500 мс. Программу запускает агент на колонке. Телефон только проверяет и передаёт файл.

| Component | Evidence |
| --- | --- |
| Source | [pcm-output-r4-buffered.c](../r4-playback-bench/pcm-output-r4-buffered.c) |
| Recipe | [GitHub Actions, Zig 0.14.1, ARM hard float](../.github/workflows/jacob-r4-buffered-arm.yml) |
| Build | [50844878887](https://github.com/indila334-lab/jacob-mini2/actions/runs/50844878887) at [934147b](https://github.com/indila334-lab/jacob-mini2/commit/934147bdce43963fd00c5b1db5e20e9fa0b2855a) |
| Installed name | `pcm-output-armhf` · 875164 bytes |
| Expected hashes | [R4diag](https://github.com/indila334-lab/jacob-mini2/blob/6b7c9bcbd167dcce4d5ad72a615aab081f40d5d2/recovery/baselines/r4diag/SHA256SUMS) · [R5](https://github.com/indila334-lab/jacob-mini2/blob/6b7c9bcbd167dcce4d5ad72a615aab081f40d5d2/recovery/baselines/r5/SHA256SUMS) · [Duo1](https://github.com/indila334-lab/jacob-mini2/blob/fe94ec50541c2783c60b5aad2b1cd1e9aca277f3/natural/duo1-ram-release.json) |

The build produced `pcm-output-r4-buffered-armhf`. Only the filename changed. No owner files were used. This Git copy remains available independently of Actions artifact retention. Verify the ELF itself from the repository root with `(cd duo1 && sha256sum -c SHA256SUMS)`. Debug paths can change the bytes in a local rebuild. Keep the original Duo1 checksum.
