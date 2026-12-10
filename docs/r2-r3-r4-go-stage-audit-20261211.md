# R2 / R3 / R4 / R4diag: comparison of successful voice path and failed Go stage

Created 2026-12-11 UTC. This file documents source-level findings, not remote device observations. No private credentials, user audio, network details or full private controller sources are reproduced.

## Evidence checked

Existing original (unchanged) controller sources in the owner's legacy repo:
- `v2-live-trial-explicit-stop-r2.sh` (Git blob `c42fd06afba2af17c1e257c9598c8340b7e283e2`).
- `v2-live-trial-explicit-stop-r3.sh` (Git blob `5fb4c1834b7c7f8e0bf976e1cc8250d848c9971b`).
- `v2-dialogue-trial-r4.sh` (Git blob `b7a4a734339515eb73554fe18c568a2d977b65fa`).
- `run-v2-dialogue-r4-from-termux.sh` (Git blob `82c8c8b0c66878a2e1aad32ba2737c7c19e8354e`).
- Original R4diag first capture Rust source (blob `dbded244e8574c4a33c89182af517d8a10f343c6`).

Public Jacob baseline Go source on commit `5ced009d9f367b2587e3f3c73dc8be3c7cc68725`:
- `connector/auto-connector.go` blob `54f3f5a532215dd562a4fe028bc8409caed20b13`
- `connector/device-dialogue.go` blob `4a0c148c9e5a3d16e83bd4729b0a3e1602c81ced`

New Go source on successful ARM build commit `6d937a3b867f10f6a6bdde7f773aeb9428abf277`:
- `connector/auto-connector.go` blob `13bbed594389668bb21c62067a7ce9caeecb2b6a`
- `connector/device-dialogue.go` blob `1cac5541ce62a7b6af7ca432a0d19d492ebdb652`

Release and stage:
- Go connector new sha256 `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`.
- Current raw-vs-VQE second capture staged sha256 `d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3`.
- Current proposed minimal stage-only installer Git blob `f1e78bd17d8305712f6d7cdc01565219cc2d539c`; offline CI 12/12 passed, **physical stage preflight failed**.
- Previous stricter version also failed remote preflight. Both returned BEFORE downloading/modifying anything on Mini2 after local verification and SSH remote status.

## Correct comparison: runtime safeguards versus *new installer* checks

### R2 / R3 runtime safeguards, real source

Their controllers verify existing self-test, earlier successfully restored trials, guardian/launcher, stock config and stock processes, hardware microphone unmuted, no simultaneous capture lock, available RAM/tmpfs, exact binary SHA256s, and full stock restoration after any trial. R4 inherits the same preflight/restore structure and adds a separately SHA-pinned follow-up binary plus a two-turn completion receipt. These **runtime safety features must NOT be removed**.

### Changes in the new Go build, compared to first successful speech

Original Go awaited cloud `tts.start` to stop/release the first source, causing first Rust source queue to fill if the backend did not reply quickly. New Go signals `input_end` only after successful `listen.stop` write, and the turn owner then releases the source with the existing ACK. `sync.Once` makes release idempotent. Playback's ALSA player is created only on actual backend `tts.start` and only after source release. The websocket remains the SAME session across both turns. No changes were made to original Rust first capture, old R2/R3/R4 controllers, the current raw-level follow-up ELF or stock Alice. Tests including a delayed backend, a failed release receipt and two-turn response passed in public ARM Go CI [48670542269](https://github.com/indila334-lab/jacob-mini2/actions/runs/48670542269).

**Therefore: the new Go code is not responsible for the installer failing, because the new executable never reached the device.** The previous `stream queue full` incident is plausibly fixed by this Go change but the fix has **not** been validated physically.

### Actual staging failure

User ran the original and the reduced R4diag Go staging script. Both printed local release SHA validation, phone verification, SSH remote verification and stock-running, then `R4DIAG_*_ERROR=remote_preflight_not_safe`. These lines are from the stage installer, not the underlying runtime controller. The failed compound remote predicate checked many things beyond the original R2/R3 *runtime* preflight, including exact assumed remote binary locations/hashes, state of an archived previous trial, and unique backup paths.

**The first reduction was incomplete and overclaimed:** it removed strict last-log/extra previous-run gates but left other independent staging predicates. Original R2/R3 runtime preflight is NOT identical to the new Go stage preflight, and it was wrong to describe them as the same protection profile.

From the text alone, the exact remote condition cannot be established. In particular, `R4DIAG_STOCK_RUNNING` rules in stock processes at the time of the *phone's own verification*, but **does not** prove the SHA of `v2-binaries-r4diag/jacob-auto-connector-arm`, the distinct `v2-binaries-r4/jacob-auto-connector-arm`, or presence of all expected R4diag backups. A controller-log `RESTORE=confirmed` suggests but does not independently prove every other file predicate at the later stage time.

**Do not disable the runtime stock/rollback/record/identity protection or guess the Go SHA.** Read these missing properties without modifying the device. The previously published `r4diag/go_earlyrelease_preflight_readonly.sh` at commit `6c9215ae3d40f7c3326b7935a7c45888ea1bf05d` is read-only and reports each of the 24 former predicates as PASS/FAIL; ignore flags corresponding only to intentionally removed extra old error text when evaluating the new streamlined stage. It discloses no file contents or stored secrets, only condition labels. After inspecting actual failed predicates, fix *the incorrect assumption* rather than bypass real device verification. Do not retry the same install before this read-only result.

## Exact-match, read-only remote audit (no more installation guesses)

The prior 24-check reader also included checks the owner explicitly requested we remove. To avoid confusing an irrelevant FAIL with a real blocker, a new **18-check read-only** `r4diag/go_r4baseline_checkonly.sh` (source commit `df31794a88b706ba6ff5ff1c5af5abb9004f4ca5`, Git blob `23c2576c5fa80e20a3865f7b2717ef246b20af72`) now mirrors the *reduced* Go stage preflight only. Its test CI [48674280892](https://github.com/indila334-lab/jacob-mini2/actions/runs/48674280892) is **SUCCESS**, with 18 expected predicates, Bash syntax and no modifying commands.

The reader checks stock maind/quasar, syntactically valid controller and guardian, active and original R4 Go file SHA, staged raw-VQE follower SHA, previous trial directory/restored marker, no retained `client.json`, and unique write/backup destinations. It **does not** demand old log strings, guardian-finished, prior exit or phone invitation text. It prints only PASS/FAIL labels (no log contents/audio/keys), changes no device files, and is the next exact hardware discriminator. **No result has yet been obtained from the owner’s Mini2.**

## Physical preflight root cause resolved in code (owner output, 2026-12-10 23:39 UTC)

Owner ran exact read-only 18-predicate checker. **17 PASS, exactly one FAIL:** `R4DIAG_GOBASE_CHECK_FAIL=go_connector_sha`. Specifically, the R4diag active `v2-binaries-r4diag/jacob-auto-connector-arm` SHA256 differs from hardcoded **original R4** Go SHA `22f826af...`. The **original R4 Go** passed both presence and SHA checks. The **raw-versus-VQE follow-up** passed presence and SHA checks. Stock Alice, controller and guardian syntax, prior restored receipt, inactive client config and unique backup paths all PASS. The `R4DIAG_GOEARLY_FAILURE_COUNT=1` line in the old diagnostic was a leftover output label, not a second failure. Real current Go digest has not been emitted by the checker, so it remains unknown and must NOT be guessed.

**Corrected source:** `r4diag/install_go_controller_pinned_from_termux.sh` exact commit `9487c3aaed99b670834906ef5fa56297df266eff`, Git blob `9b7b19efa794c8915da83e6f5579ea4fc8ace804`. Instead of assuming active R4diag Go equals old R4 SHA, stage uses SSH **read-only SHA256** of the installed active Go and requires its hex syntax; fetches current active R4diag controller (as older install did) and passes the observed SHA plus the new pinned release SHA to `r4diag/patch_go_controller_current_pin.py` commit `da0738545bde89d3446a635747568eb0e86bd506`, Git blob `f1a7c69403d9bcb7a1818dc5de34ac7315f33a2f`. The patcher refuses unless the controller already contains exactly one Go `verify_binary` with that exact observed digest, and only replaces its 64 hex characters. Original R4 legacy SHA remains separately pinned, raw-VQE follow-up pin preserved. Prior restored receipt, stock processes, working controller/guardian, owner-only stage, backups, unique trial archive, atomic remote swap and compensating rollback remain unchanged. No voice run or firmware change. If active Go happens already to equal the new SHA, it fails closed rather than falsely reporting success without checking the controller.

**15 offline tests and ARM release SHA gate:** [48674780862](https://github.com/indila334-lab/jacob-mini2/actions/runs/48674780862) **SUCCESS**. Offline test explicitly simulates a current R4diag Go with a different digest from original R4 and rejects mismatched controller pin, multiple pins and invalid digests. Original new Go ARM release remains `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`, CI [48670542269](https://github.com/indila334-lab/jacob-mini2/actions/runs/48670542269) SUCCESS.

**Device status:** no physical installation of corrected Go version yet. Prior Go install attempts both failed at preflight without changing files. Stock Alice continues working. Next one Termux stage-only command should verify install script exact Git blob before executing. `--live` remains a separate owner action after stage receipt.

## 2026-12-10 23:46 UTC: physical Go swap succeeded; phone --verify is stale

Owner physical Termux output of precisely pinned installer `9487c3aaed99b670834906ef5fa56297df266eff`:

- `R4DIAG_GO_PIN_MATCHES_CURRENT_BINARY=yes`, `R4DIAG_GO_CONTROLLER_ONLY_ONE_SHA_REPLACED=yes`.
- `R4DIAG_GOPIN_OLD_ONE_TURN_ARCHIVED`, `R4DIAG_GOPIN_NEW_GO_CONNECTOR_INSTALLED`, `R4DIAG_GOPIN_CONTROLLER_SHA_PIN_INSTALLED`.
- `R4DIAG_GOPIN_ORIGINAL_R4_GO_UNTOUCHED`, `R4DIAG_GOPIN_ALICE_STOCK_UNTOUCHED`.
- The install then invoked the **separate local Termux** `$HOME/jacob-r4diag/r4diag-phone.sh --verify` and failed `R4DIAG_ERROR=remote_diag_integrity`, `R4DIAG_GOPIN_ERROR=updated_diag_verify`.

Interpretation: **the Go update is installed**. Failure is in the post-install phone-side verifier, which was not updated by this stage. Phone script may still pin the previous Go SHA and/or an earlier controller; exact assertion unproven without reading the actual installed phone script. The GitHub repository does NOT currently contain the original Termux ZIP or the complete `r4diag-phone.sh` source. Do not claim to have inspected it, and do not rerun installer or voice trial. Next necessary data is read-only `grep` around `remote_diag_integrity` and `jacob-auto-connector-arm` in the existing phone script (redact any secret values); then write **one SHA-only phone checker change** (not new device Go install), preserving existing --verify integrity, backups and restoration. **Do not bypass integrity or blindly replace hashes.**

## Physical post-install phone `--verify` root cause, and exact one-line fix

Owner provided the actual installed Termux `r4diag-phone.sh` around lines 28–120. Two **different** SHA responsibilities exist in that script:

- `check_local_payload` line 35 checks the existing original payload stored on the phone via `go_file` against `go_sha`; this still guards against local input corruption, and **MUST NOT CHANGE**.
- `check_remote_diag` line 60 compares the already-replaced remote R4diag `$bin/jacob-auto-connector-arm` to the same **old** `go_sha`. This predicate is stale after a successful Go connector swap. All other `check_remote_diag` predicates, including control/guardian syntax, executable status, remote PCM SHA and controller/guardian references, were not modified by the Go installer.
- Original R4 checks compare its own `old_go_sha` to the legacy R4 binary, so that pin is also **NOT changed**. Phone staging `prepare_sources` continues to refer to its original Go file/sha and is untouched. No R2/R3/R4 runtime safeguards removed.

Source-only patch `r4diag/patch_phone_remote_go_receipt.py`, pin commit `7b13735b2df8df511696bf93ffb4a71ee0c023ba`, Git blob `86ec89b54fc53d4f072fb4d2eb987284501601fd`, changes **only** the exact complete `check_remote_diag` Go SHA comparison line. It replaces that **remote-only** expected value with the *already installed* Go SHA256 `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`. It refuses missing/multiple or already-edited anchors and verifies the local/legacy original safeguards remain unchanged.

Termux-only installer `r4diag/install_phone_remote_go_receipt_from_termux.sh`, exact commit `f4275c784da0bf8eab09327ad32b22e18a5c238a`, Git blob `18a64c15fbf6d6573883f349b9d79fc962b8a6c8`. With **`--repair-verify-only`** it downloads and verifies the pinned patcher; stages a byte-exact updated runner in the phone directory; verifies Bash syntax, mode, old file backup, then atomically swaps **only** phone `r4diag-phone.sh`; invokes `bash "$phone" --verify` (read-only SSH verification of the **existing** column); if that fails, restores the old phone script. It does NOT re-stage remote Go/controller, invoke `--live`, stop stock Alice or alter original R2/R3/R4. The post-install phone check's entire existing predicate set remains enabled.

Offline test CI [48676165571](https://github.com/indila334-lab/jacob-mini2/actions/runs/48676165571) **SUCCESS, 11/11 cases** against the exact excerpt supplied by owner, including one-line delta, double patch refusal, unknown source rejection, local old-payload invariant, old-R4 SHA and remote-only scope. **Phone patch has not yet been executed by owner**; exact runtime `--verify` success still pending.

## 2026-12-10 23:54 UTC: escaped Bash quote fix for exact phone runner

Owner executed prior phone-only installer, and it failed **before any backup or swap** with `ValueError: expected exactly one unmodified remote Go check, found 0` and `R4DIAG_GOPHONE_ERROR=unexpected_phone_runner`. This was a **test fixture error in our prior patcher**, not a device integrity error: original phone line from owner's real `grep` is `test \\"\\$(sha256sum ...)\\" = '$go_sha';` inside the SSH remote string. The former Python patcher erroneously expected unescaped double quotes `test "\\$(sha256sum ...)"`. Our synthetic unit fixture had the same mistaken quote escaping, so its previous green tests were inadequate. The unmodified original phone runner remains in place and the Mini2 already has the newer Go/controller from the successful previous stage.

**Correction:** `r4diag/patch_phone_remote_go_receipt.py` commit `a5ed9a1fa1e8c67f9691b4efa4db2888382d32d5`, Git blob `87dc4902288ff5cf6b6e55936d33fcf5313a5ada`. Now matches exactly the supplied escaped Bash source line; edits only that remote SHA check, and retains original local Go payload SHA, original R4 Go pin, source staging and full guardian/stock protection. Regression fixture in `r4diag/test_phone_remote_go_receipt.py` now uses **raw bytes** containing the real `\\"` and `\\# R2 / R3 / R4 / R4diag: comparison of successful voice path and failed Go stage

Created 2026-12-11 UTC. This file documents source-level findings, not remote device observations. No private credentials, user audio, network details or full private controller sources are reproduced.

## Evidence checked

Existing original (unchanged) controller sources in the owner's legacy repo:
- `v2-live-trial-explicit-stop-r2.sh` (Git blob `c42fd06afba2af17c1e257c9598c8340b7e283e2`).
- `v2-live-trial-explicit-stop-r3.sh` (Git blob `5fb4c1834b7c7f8e0bf976e1cc8250d848c9971b`).
- `v2-dialogue-trial-r4.sh` (Git blob `b7a4a734339515eb73554fe18c568a2d977b65fa`).
- `run-v2-dialogue-r4-from-termux.sh` (Git blob `82c8c8b0c66878a2e1aad32ba2737c7c19e8354e`).
- Original R4diag first capture Rust source (blob `dbded244e8574c4a33c89182af517d8a10f343c6`).

Public Jacob baseline Go source on commit `5ced009d9f367b2587e3f3c73dc8be3c7cc68725`:
- `connector/auto-connector.go` blob `54f3f5a532215dd562a4fe028bc8409caed20b13`
- `connector/device-dialogue.go` blob `4a0c148c9e5a3d16e83bd4729b0a3e1602c81ced`

New Go source on successful ARM build commit `6d937a3b867f10f6a6bdde7f773aeb9428abf277`:
- `connector/auto-connector.go` blob `13bbed594389668bb21c62067a7ce9caeecb2b6a`
- `connector/device-dialogue.go` blob `1cac5541ce62a7b6af7ca432a0d19d492ebdb652`

Release and stage:
- Go connector new sha256 `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`.
- Current raw-vs-VQE second capture staged sha256 `d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3`.
- Current proposed minimal stage-only installer Git blob `f1e78bd17d8305712f6d7cdc01565219cc2d539c`; offline CI 12/12 passed, **physical stage preflight failed**.
- Previous stricter version also failed remote preflight. Both returned BEFORE downloading/modifying anything on Mini2 after local verification and SSH remote status.

## Correct comparison: runtime safeguards versus *new installer* checks

### R2 / R3 runtime safeguards, real source

Their controllers verify existing self-test, earlier successfully restored trials, guardian/launcher, stock config and stock processes, hardware microphone unmuted, no simultaneous capture lock, available RAM/tmpfs, exact binary SHA256s, and full stock restoration after any trial. R4 inherits the same preflight/restore structure and adds a separately SHA-pinned follow-up binary plus a two-turn completion receipt. These **runtime safety features must NOT be removed**.

### Changes in the new Go build, compared to first successful speech

Original Go awaited cloud `tts.start` to stop/release the first source, causing first Rust source queue to fill if the backend did not reply quickly. New Go signals `input_end` only after successful `listen.stop` write, and the turn owner then releases the source with the existing ACK. `sync.Once` makes release idempotent. Playback's ALSA player is created only on actual backend `tts.start` and only after source release. The websocket remains the SAME session across both turns. No changes were made to original Rust first capture, old R2/R3/R4 controllers, the current raw-level follow-up ELF or stock Alice. Tests including a delayed backend, a failed release receipt and two-turn response passed in public ARM Go CI [48670542269](https://github.com/indila334-lab/jacob-mini2/actions/runs/48670542269).

**Therefore: the new Go code is not responsible for the installer failing, because the new executable never reached the device.** The previous `stream queue full` incident is plausibly fixed by this Go change but the fix has **not** been validated physically.

### Actual staging failure

User ran the original and the reduced R4diag Go staging script. Both printed local release SHA validation, phone verification, SSH remote verification and stock-running, then `R4DIAG_*_ERROR=remote_preflight_not_safe`. These lines are from the stage installer, not the underlying runtime controller. The failed compound remote predicate checked many things beyond the original R2/R3 *runtime* preflight, including exact assumed remote binary locations/hashes, state of an archived previous trial, and unique backup paths.

**The first reduction was incomplete and overclaimed:** it removed strict last-log/extra previous-run gates but left other independent staging predicates. Original R2/R3 runtime preflight is NOT identical to the new Go stage preflight, and it was wrong to describe them as the same protection profile.

From the text alone, the exact remote condition cannot be established. In particular, `R4DIAG_STOCK_RUNNING` rules in stock processes at the time of the *phone's own verification*, but **does not** prove the SHA of `v2-binaries-r4diag/jacob-auto-connector-arm`, the distinct `v2-binaries-r4/jacob-auto-connector-arm`, or presence of all expected R4diag backups. A controller-log `RESTORE=confirmed` suggests but does not independently prove every other file predicate at the later stage time.

**Do not disable the runtime stock/rollback/record/identity protection or guess the Go SHA.** Read these missing properties without modifying the device. The previously published `r4diag/go_earlyrelease_preflight_readonly.sh` at commit `6c9215ae3d40f7c3326b7935a7c45888ea1bf05d` is read-only and reports each of the 24 former predicates as PASS/FAIL; ignore flags corresponding only to intentionally removed extra old error text when evaluating the new streamlined stage. It discloses no file contents or stored secrets, only condition labels. After inspecting actual failed predicates, fix *the incorrect assumption* rather than bypass real device verification. Do not retry the same install before this read-only result.

## Exact-match, read-only remote audit (no more installation guesses)

The prior 24-check reader also included checks the owner explicitly requested we remove. To avoid confusing an irrelevant FAIL with a real blocker, a new **18-check read-only** `r4diag/go_r4baseline_checkonly.sh` (source commit `df31794a88b706ba6ff5ff1c5af5abb9004f4ca5`, Git blob `23c2576c5fa80e20a3865f7b2717ef246b20af72`) now mirrors the *reduced* Go stage preflight only. Its test CI [48674280892](https://github.com/indila334-lab/jacob-mini2/actions/runs/48674280892) is **SUCCESS**, with 18 expected predicates, Bash syntax and no modifying commands.

The reader checks stock maind/quasar, syntactically valid controller and guardian, active and original R4 Go file SHA, staged raw-VQE follower SHA, previous trial directory/restored marker, no retained `client.json`, and unique write/backup destinations. It **does not** demand old log strings, guardian-finished, prior exit or phone invitation text. It prints only PASS/FAIL labels (no log contents/audio/keys), changes no device files, and is the next exact hardware discriminator. **No result has yet been obtained from the owner’s Mini2.**

## Physical preflight root cause resolved in code (owner output, 2026-12-10 23:39 UTC)

Owner ran exact read-only 18-predicate checker. **17 PASS, exactly one FAIL:** `R4DIAG_GOBASE_CHECK_FAIL=go_connector_sha`. Specifically, the R4diag active `v2-binaries-r4diag/jacob-auto-connector-arm` SHA256 differs from hardcoded **original R4** Go SHA `22f826af...`. The **original R4 Go** passed both presence and SHA checks. The **raw-versus-VQE follow-up** passed presence and SHA checks. Stock Alice, controller and guardian syntax, prior restored receipt, inactive client config and unique backup paths all PASS. The `R4DIAG_GOEARLY_FAILURE_COUNT=1` line in the old diagnostic was a leftover output label, not a second failure. Real current Go digest has not been emitted by the checker, so it remains unknown and must NOT be guessed.

**Corrected source:** `r4diag/install_go_controller_pinned_from_termux.sh` exact commit `9487c3aaed99b670834906ef5fa56297df266eff`, Git blob `9b7b19efa794c8915da83e6f5579ea4fc8ace804`. Instead of assuming active R4diag Go equals old R4 SHA, stage uses SSH **read-only SHA256** of the installed active Go and requires its hex syntax; fetches current active R4diag controller (as older install did) and passes the observed SHA plus the new pinned release SHA to `r4diag/patch_go_controller_current_pin.py` commit `da0738545bde89d3446a635747568eb0e86bd506`, Git blob `f1a7c69403d9bcb7a1818dc5de34ac7315f33a2f`. The patcher refuses unless the controller already contains exactly one Go `verify_binary` with that exact observed digest, and only replaces its 64 hex characters. Original R4 legacy SHA remains separately pinned, raw-VQE follow-up pin preserved. Prior restored receipt, stock processes, working controller/guardian, owner-only stage, backups, unique trial archive, atomic remote swap and compensating rollback remain unchanged. No voice run or firmware change. If active Go happens already to equal the new SHA, it fails closed rather than falsely reporting success without checking the controller.

**15 offline tests and ARM release SHA gate:** [48674780862](https://github.com/indila334-lab/jacob-mini2/actions/runs/48674780862) **SUCCESS**. Offline test explicitly simulates a current R4diag Go with a different digest from original R4 and rejects mismatched controller pin, multiple pins and invalid digests. Original new Go ARM release remains `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`, CI [48670542269](https://github.com/indila334-lab/jacob-mini2/actions/runs/48670542269) SUCCESS.

**Device status:** no physical installation of corrected Go version yet. Prior Go install attempts both failed at preflight without changing files. Stock Alice continues working. Next one Termux stage-only command should verify install script exact Git blob before executing. `--live` remains a separate owner action after stage receipt.

## 2026-12-10 23:46 UTC: physical Go swap succeeded; phone --verify is stale

Owner physical Termux output of precisely pinned installer `9487c3aaed99b670834906ef5fa56297df266eff`:

- `R4DIAG_GO_PIN_MATCHES_CURRENT_BINARY=yes`, `R4DIAG_GO_CONTROLLER_ONLY_ONE_SHA_REPLACED=yes`.
- `R4DIAG_GOPIN_OLD_ONE_TURN_ARCHIVED`, `R4DIAG_GOPIN_NEW_GO_CONNECTOR_INSTALLED`, `R4DIAG_GOPIN_CONTROLLER_SHA_PIN_INSTALLED`.
- `R4DIAG_GOPIN_ORIGINAL_R4_GO_UNTOUCHED`, `R4DIAG_GOPIN_ALICE_STOCK_UNTOUCHED`.
- The install then invoked the **separate local Termux** `$HOME/jacob-r4diag/r4diag-phone.sh --verify` and failed `R4DIAG_ERROR=remote_diag_integrity`, `R4DIAG_GOPIN_ERROR=updated_diag_verify`.

Interpretation: **the Go update is installed**. Failure is in the post-install phone-side verifier, which was not updated by this stage. Phone script may still pin the previous Go SHA and/or an earlier controller; exact assertion unproven without reading the actual installed phone script. The GitHub repository does NOT currently contain the original Termux ZIP or the complete `r4diag-phone.sh` source. Do not claim to have inspected it, and do not rerun installer or voice trial. Next necessary data is read-only `grep` around `remote_diag_integrity` and `jacob-auto-connector-arm` in the existing phone script (redact any secret values); then write **one SHA-only phone checker change** (not new device Go install), preserving existing --verify integrity, backups and restoration. **Do not bypass integrity or blindly replace hashes.**

## Physical post-install phone `--verify` root cause, and exact one-line fix

Owner provided the actual installed Termux `r4diag-phone.sh` around lines 28–120. Two **different** SHA responsibilities exist in that script:

- `check_local_payload` line 35 checks the existing original payload stored on the phone via `go_file` against `go_sha`; this still guards against local input corruption, and **MUST NOT CHANGE**.
- `check_remote_diag` line 60 compares the already-replaced remote R4diag `$bin/jacob-auto-connector-arm` to the same **old** `go_sha`. This predicate is stale after a successful Go connector swap. All other `check_remote_diag` predicates, including control/guardian syntax, executable status, remote PCM SHA and controller/guardian references, were not modified by the Go installer.
- Original R4 checks compare its own `old_go_sha` to the legacy R4 binary, so that pin is also **NOT changed**. Phone staging `prepare_sources` continues to refer to its original Go file/sha and is untouched. No R2/R3/R4 runtime safeguards removed.

Source-only patch `r4diag/patch_phone_remote_go_receipt.py`, pin commit `7b13735b2df8df511696bf93ffb4a71ee0c023ba`, Git blob `86ec89b54fc53d4f072fb4d2eb987284501601fd`, changes **only** the exact complete `check_remote_diag` Go SHA comparison line. It replaces that **remote-only** expected value with the *already installed* Go SHA256 `1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387`. It refuses missing/multiple or already-edited anchors and verifies the local/legacy original safeguards remain unchanged.

Termux-only installer `r4diag/install_phone_remote_go_receipt_from_termux.sh`, exact commit `f4275c784da0bf8eab09327ad32b22e18a5c238a`, Git blob `18a64c15fbf6d6573883f349b9d79fc962b8a6c8`. With **`--repair-verify-only`** it downloads and verifies the pinned patcher; stages a byte-exact updated runner in the phone directory; verifies Bash syntax, mode, old file backup, then atomically swaps **only** phone `r4diag-phone.sh`; invokes `bash "$phone" --verify` (read-only SSH verification of the **existing** column); if that fails, restores the old phone script. It does NOT re-stage remote Go/controller, invoke `--live`, stop stock Alice or alter original R2/R3/R4. The post-install phone check's entire existing predicate set remains enabled.

Offline test CI [48676165571](https://github.com/indila334-lab/jacob-mini2/actions/runs/48676165571) **SUCCESS, 11/11 cases** against the exact excerpt supplied by owner, including one-line delta, double patch refusal, unknown source rejection, local old-payload invariant, old-R4 SHA and remote-only scope. **Phone patch has not yet been executed by owner**; exact runtime `--verify` success still pending.

 escapes, and checks patched shell with `bash -n`.

**New separate installer:** `r4diag/install_phone_remote_go_receipt_v2_from_termux.sh`, exact commit `879faa5868c21e0b1694937f8bbe46f4669ccc89`, Git blob **`fd706487fb0f90a9aecfe66eaef228cd3d9f32dd`**. Local-only `--repair-verify-only`, backed up under a distinct `.before-remote-go-receipt-v2-20261211`, invokes read-only `--verify`, reverts phone runner on failure. No remote installation, no `--live`, no firmware, no R2/R3/R4 changes. New independent CI [48677040310](https://github.com/indila334-lab/jacob-mini2/actions/runs/48677040310) **SUCCESS, 13/13 owner-line regressions**. No actual user execution of v2 yet.

## Separate second-turn fix still pending

Even if the new Go connection fixes first-turn capture queue overflow, the installed raw-vs-VQE follower has not produced a successful second question. Its physical measurement has never run to second turn after the Go queue failure. The separate XiaoZhi-style continuous-window study passed software tests but has **NOT** been installed.
