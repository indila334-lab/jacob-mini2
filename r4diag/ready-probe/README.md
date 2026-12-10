# R4diag: second-turn microphone READY contract (hardware stage pending)

**As of 2026-12-10, 22:40 UTC.** This is the public, non-secret technical checkpoint. Do not copy private configuration, credentials, phone SSH keys or raw user audio here.

## Verified actual Mini2 observations

- First wake and first turn are audible and complete; playback drained.
- Follow-up Rust source receives audio: 936 Audio events, 0 discarded, 16 calibration events and 920 listening events during the 30s idle; no speech-onset event, no second response.
- Existing stock recovery checks reported confirmed; no need to change the stock service or run old live again.
- Phone prompt from inspected live runner: after first playback drained, it waits for `JACOB_FOLLOWUP_ARMED` (which precedes calibration), then prints second question invitation. The user can speak too early; this is a real sequencing defect. It does NOT prove that it caused the previous physical idle.

## Source and public CI

- `followup/jacob_followup_capture.rs`: emits `JACOB_FOLLOWUP_LISTENING_READY` only after 16 actual captured calibration Audio frames and `JACOB_FOLLOWUP_READY_AFTER_MS`; on idle prints aggregate-only scalar amplitudes and streak counts. No PCM/transcript is logged and 2x/3-frame onset unchanged.
- `followup/followup_gate.rs`: aggregate-only measurements, gate threshold unchanged.
- ARMv7hf build CI [48663626445](https://github.com/indila334-lab/jacob-mini2/actions/runs/48663626445) **SUCCESS**, 9 pure gate tests and 18 module tests, ABI GLIBC 2.18 supported.
- Experimental release `v2-followup-capture-ready-diag-20261210` has binary sha256 `c2630d446f5afde6d3701fce6b923f39484ba2c12073a1928fc5ab3cd9667f5b`, matching sources and license.
- `r4diag/install_ready_diag_from_termux.sh` exact commit `9f30c2e8615185fbb7d66a7dca5eba442be108c6`, Git blob `0cd199664c9ad30f70990f8e2008886028547d7a`. Stage-only installer pins installed previous diag ELF SHA `ebefd18cccce118cd54c2477afacaad156d3c11e7567b07e9cb1cab2ff2d534d`, new SHA above, and legacy R4 original `4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e` distinctly. Requires stock Alice running and prior trial restored + logs and no credentials. Backs up controller, followup ELF and phone runner, archives previous one-turn trial, atomically stages only R4diag follow-up and controller, substitutes one local phone `await_marker JACOB_FOLLOWUP_ARMED 35` with `await_marker JACOB_FOLLOWUP_LISTENING_READY 35`; syntax and verify checks. **Does NOT invoke --live.**
- Host safety installer tests [48664586980](https://github.com/indila334-lab/jacob-mini2/actions/runs/48664586980) **SUCCESS** 9/9. They are static/synthetic tests, not Mini2 hardware success.

## Physical Mini 2 stage completed (owner Termux, 2026-12-10 22:42 UTC)

The owner ran exact pinned installer `9f30c2e8615185fbb7d66a7dca5eba442be108c6` after verifying Git blob `0cd199664c9ad30f70990f8e2008886028547d7a` and shell syntax. Its real device output included:

- `R4DIAG_READYFIX_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED`
- `R4DIAG_READYFIX_PHONE_PROMPT_PATCH_VERIFIED`
- `R4DIAG_READYFIX_OLD_ONE_TURN_ARCHIVED`
- `R4DIAG_READYFIX_NEW_WAKEFREE_BINARY_INSTALLED`
- `R4DIAG_READYFIX_CONTROLLER_SHA_PIN_INSTALLED`
- `R4DIAG_READYFIX_ORIGINAL_R4_ELF_UNTOUCHED`
- `R4DIAG_READYFIX_ALICE_STOCK_UNTOUCHED`
- `R4DIAG_READYFIX_PHONE_BACKUP_PRESERVED`
- `R4DIAG_READYFIX_PHONE_PROMPT_READY_ONLY_INSTALLED`
- `R4DIAG_READYFIX_STAGED_READY_SEPARATE_LIVE`
- `R4DIAG_READYFIX_NO_VOICE_RUN`

**Thus physical install is confirmed; no live voice session for this release has occurred.** Next ONE separate owner command is `bash "$HOME/jacob-r4diag/r4diag-phone.sh" --live`; say first question at first prompt, wait for **actual second prompt** gated by `JACOB_FOLLOWUP_LISTENING_READY`, then ask the second without «Алиса». Confirm actual audible answers, `JACOB_DIALOGUE_TURNS_COMPLETED=2`, and stock restoration. If idle again, inspect `JACOB_FOLLOWUP_READY_AFTER_MS`, scalar CAL/LISTEN amplitudes and streak before changing threshold. Do not mix R5 or rerun installer.

## Current next step

With owner on same LAN, only ONE Termux `--stage-only` command, downloading installer at exact pinned commit and verifying Git blob `0cd199...`; physical stage outcome not yet observed. If success, verify markers `R4DIAG_READYFIX_NEW_WAKEFREE_BINARY_INSTALLED`, `R4DIAG_READYFIX_PHONE_PROMPT_READY_ONLY_INSTALLED`, `R4DIAG_READYFIX_ALICE_STOCK_UNTOUCHED`, `R4DIAG_READYFIX_STAGED_READY_SEPARATE_LIVE`, `R4DIAG_READYFIX_NO_VOICE_RUN`. Only then separate voice test. Need user audible confirmation for first AND second answer and both `TURNS_COMPLETED=2` and `RESTORE=confirmed`. If followup still idle, inspect new scalar metrics; do not lower gate blindly.

Do not modify legacy R3/R4, firmware, first-turn capture, Go client, playback or permanent stock boot config. Long-term R5 is separate.
