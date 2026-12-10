#!/data/data/com.termux/files/usr/bin/bash
# Tested R4diag follow-up fix: independently replace ONLY the R4diag follow-up
# binary hardlink with a pinned ELF and update its controller's exact hash.
# Preserve original R4, R3, first-turn capture, Go, playback, guardian, logs,
# firmware and stock Alice. Stage ONLY; --live is NEVER invoked.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
fail(){ echo "R4DIAG_READYFIX_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_pack_missing
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail invalid_stage
command -v curl >/dev/null && command -v python3 >/dev/null && command -v git >/dev/null || fail phone_tool_missing
oldsha=ebefd18cccce118cd54c2477afacaad156d3c11e7567b07e9cb1cab2ff2d534d
legacysha=4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e
newsha=c2630d446f5afde6d3701fce6b923f39484ba2c12073a1928fc5ab3cd9667f5b
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-readydiag-20261210"
fix="$base/jacob_followup_capture"
guard="$stage/v2-guardian-r4diag.sh"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
ctl_backup="$ctl.before-readydiag-20261210.sh"
bin_backup="$fix.before-readydiag-20261210"
new_ctl="$ctl.readydiag-20261210.new"
new_bin="$fix.readydiag-20261210.new"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-followup-capture-ready-diag-20261210/jacob_followup_capture" \
 -o "$tmp/followup.elf" || fail public_release_download
[ "$(sha256sum "$tmp/followup.elf" | cut -d ' ' -f 1)" = "$newsha" ] || fail release_binary_sha
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/7a6ea00e1430d0d9779e6d2b8e3a21a24b01317d/r4diag/patch_followup_digest_ready.py" \
 -o "$tmp/patch.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch.py")" = "00dcbdee1d104c6cbda404423a21c5f2409bfe64" ] || fail patcher_sha
echo R4DIAG_READYFIX_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED
bash "$home/r4diag-phone.sh" --verify || fail original_diag_not_valid

# The exact current R4diag Termux runner was confirmed in the owner's read-only
# grep output: show the second prompt ONLY after actual hardware calibration.
# Refuse unexpected phones BEFORE any remote write.
phone="$home/r4diag-phone.sh"
phone_backup="$phone.before-readydiag-20261210"
phone_new="$phone.readydiag-20261210.new"
[ -f "$phone" ] && [ ! -L "$phone" ] && [ ! -e "$phone_backup" ] &&
[ ! -L "$phone_backup" ] && [ ! -e "$phone_new" ] && [ ! -L "$phone_new" ] || fail phone_runner_not_safe
python3 - "$phone" "$tmp/patched-phone.sh" <<'PY' || fail unexpected_phone_runner
import pathlib, sys
source=pathlib.Path(sys.argv[1]).read_bytes()
old=b"await_marker JACOB_FOLLOWUP_ARMED 35; then"
new=b"await_marker JACOB_FOLLOWUP_LISTENING_READY 35; then"
prompt="ВТОРОЙ ВОПРОС БЕЗ".encode()
if source.count(old)!=1 or source.count(new)!=0 or source.count(prompt)!=1:
    raise SystemExit("unrecognized second turn wait/prompt")
if b"JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1" not in source or b"--verify" not in source:
    raise SystemExit("safety ordering markers absent")
patched=source.replace(old,new,1)
if patched.replace(new,old,1)!=source:
    raise SystemExit("changed unrelated phone bytes")
pathlib.Path(sys.argv[2]).write_bytes(patched)
PY
bash -n "$tmp/patched-phone.sh" || fail patched_phone_syntax
phoneorigsha=$(sha256sum "$phone" | cut -d ' ' -f 1)
phonepatchsha=$(sha256sum "$tmp/patched-phone.sh" | cut -d ' ' -f 1)
echo R4DIAG_READYFIX_PHONE_PROMPT_PATCH_VERIFIED

remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  [ -f '$fix' ] && [ ! -L '$fix' ] && [ -x '$fix' ];
  [ \"\$(sha256sum '$fix' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -f '$oldr4' ] && [ ! -L '$oldr4' ];
  [ \"\$(sha256sum '$oldr4' | cut -d ' ' -f 1)\" = '$legacysha' ];
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ -f '$trial/exit' ] && [ -f '$trial/restored' ] && [ -f '$trial/guardian-finished' ];
  [ ! -e '$trial/client.json' ] && [ ! -L '$trial/client.json' ];
  [ -f '$trial/controller.log' ] && [ ! -L '$trial/controller.log' ];
  grep -Fxq 'JACOB_DIALOGUE_TURNS_COMPLETED=1' '$trial/controller.log';
  grep -Fxq 'JACOB_V2_RESTORE=stock_processes_and_config_verified' '$trial/controller.log';
  [ ! -e '$saved' ] && [ ! -L '$saved' ];
  [ ! -e '$new_bin' ] && [ ! -L '$new_bin' ];
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  [ ! -e '$ctl_backup' ] && [ ! -L '$ctl_backup' ];
  [ ! -e '$bin_backup' ] && [ ! -L '$bin_backup' ]" || fail remote_preflight_not_safe

remote "cat '$ctl'" > "$tmp/original.sh" || fail controller_read
origsha=$(sha256sum "$tmp/original.sh" | cut -d ' ' -f 1)
python3 "$tmp/patch.py" "$tmp/original.sh" "$tmp/patched.sh" "$newsha" || fail unexpected_controller_version
sh -n "$tmp/patched.sh" || fail patched_syntax
patchedsha=$(sha256sum "$tmp/patched.sh" | cut -d ' ' -f 1)

# Stage both payloads while prior trial still blocks a new --live.
remote "set -eu; umask 077;
  [ ! -e '$new_bin' ] && [ ! -L '$new_bin' ];
  trap 'rm -f \"$new_bin\"' EXIT;
  cat > '$new_bin';
  [ \"\$(sha256sum '$new_bin' | cut -d ' ' -f 1)\" = '$newsha' ];
  chmod 700 '$new_bin'; trap - EXIT" < "$tmp/followup.elf" || fail stage_binary
remote "set -eu; umask 077;
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  trap 'rm -f \"$new_ctl\"' EXIT;
  cat > '$new_ctl';
  [ \"\$(sha256sum '$new_ctl' | cut -d ' ' -f 1)\" = '$patchedsha' ];
  sh -n '$new_ctl'; chmod 700 '$new_ctl'; trap - EXIT" < "$tmp/patched.sh" || fail stage_controller

# Remote commit is fail-closed and compensates an interrupted swap.
remote "sh -s -- '$stage' '$origsha' '$patchedsha' '$oldsha' '$newsha' '$legacysha'" <<'REMOTE_COMMIT'
set -eu
umask 077
stage=$1; origsha=$2; patchedsha=$3; oldsha=$4; newsha=$5; legacysha=$6
bin="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-readydiag-20261210"
fix="$bin/jacob_followup_capture"
ctl_backup="$ctl.before-readydiag-20261210.sh"
bin_backup="$fix.before-readydiag-20261210"
new_ctl="$ctl.readydiag-20261210.new"
new_bin="$fix.readydiag-20261210.new"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
stock(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock || { echo R4DIAG_READYFIX_REFUSED_STOCK_DOWN;exit 1; }
[ "$(sha "$ctl")" = "$origsha" ] && [ "$(sha "$fix")" = "$oldsha" ] &&
[ "$(sha "$oldr4")" = "$legacysha" ] &&
[ "$(sha "$new_bin")" = "$newsha" ] && [ "$(sha "$new_ctl")" = "$patchedsha" ] &&
[ -f "$trial/restored" ] && [ -f "$trial/guardian-finished" ] &&
[ -f "$trial/exit" ] && [ ! -e "$saved" ] && [ ! -e "$trial/client.json" ] &&
[ ! -e "$ctl_backup" ] && [ ! -e "$bin_backup" ] || {
 echo R4DIAG_READYFIX_REFUSED_CHANGED_STATE;exit 1;
}
cp -p "$ctl" "$ctl_backup" || exit 1
ln "$fix" "$bin_backup" || exit 1
committed=no
rollback(){
 if [ "$committed" = no ]; then
   if [ -f "$ctl_backup" ]; then cp -p "$ctl_backup" "$ctl" || true; fi
   if [ -f "$bin_backup" ]; then
     rm -f "$fix" || true
     ln "$bin_backup" "$fix" || true
   fi
 fi
}
trap rollback EXIT
mv "$new_bin" "$fix"
mv "$new_ctl" "$ctl"
[ "$(sha "$fix")" = "$newsha" ] &&
[ "$(sha "$ctl")" = "$patchedsha" ] &&
[ "$(sha "$oldr4")" = "$legacysha" ] &&
sh -n "$ctl" && stock || {
 echo R4DIAG_READYFIX_REFUSED_VALIDATION;exit 1;
}
# Archive is LAST, preserving the completed one-turn log and only then
# allowing the owner to initiate a new voice trial.
mv "$trial" "$saved"
[ -f "$saved/controller.log" ] && [ -f "$saved/restored" ] &&
[ ! -e "$trial" ] && stock || {
 echo R4DIAG_READYFIX_REFUSED_ARCHIVE_VALIDATION;exit 1;
}
committed=yes
echo R4DIAG_READYFIX_OLD_ONE_TURN_ARCHIVED
echo R4DIAG_READYFIX_NEW_WAKEFREE_BINARY_INSTALLED
echo R4DIAG_READYFIX_CONTROLLER_SHA_PIN_INSTALLED
echo R4DIAG_READYFIX_ORIGINAL_R4_ELF_UNTOUCHED
echo R4DIAG_READYFIX_ALICE_STOCK_UNTOUCHED
REMOTE_COMMIT

bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify
# Install the locally reviewed ready-only phone prompt once the new binary and
# controller are verified on the Mini2. Back up the entire old runner first.
[ "$(sha256sum "$phone" | cut -d ' ' -f 1)" = "$phoneorigsha" ] || fail phone_changed_during_stage
cp -p "$phone" "$phone_backup" || fail phone_backup_failed
cp -p "$phone" "$phone_new" || fail phone_temp_failed
cat "$tmp/patched-phone.sh" > "$phone_new" || fail phone_temp_write
[ "$(sha256sum "$phone_new" | cut -d ' ' -f 1)" = "$phonepatchsha" ] || fail phone_temp_sha
bash -n "$phone_new" || fail phone_temp_syntax
mv "$phone_new" "$phone" || fail phone_atomic_install
if ! bash "$phone" --verify; then
  cp -p "$phone_backup" "$phone" || true
  fail phone_ready_runner_verify
fi
echo R4DIAG_READYFIX_PHONE_BACKUP_PRESERVED
echo R4DIAG_READYFIX_PHONE_PROMPT_READY_ONLY_INSTALLED
echo R4DIAG_READYFIX_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_READYFIX_NO_VOICE_RUN
