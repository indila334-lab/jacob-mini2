#!/data/data/com.termux/files/usr/bin/bash
# Tested R4diag follow-up fix: independently replace ONLY the R4diag follow-up
# binary hardlink with a pinned ELF and update its controller's exact hash.
# Preserve original R4, R3, first-turn capture, Go, playback, guardian, logs,
# firmware and stock Alice. Stage ONLY; --live is NEVER invoked.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
fail(){ echo "R4DIAG_FOLLOWFIX_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_pack_missing
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail invalid_stage
command -v curl >/dev/null && command -v python3 >/dev/null && command -v git >/dev/null || fail phone_tool_missing
oldsha=4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e
newsha=ebefd18cccce118cd54c2477afacaad156d3c11e7567b07e9cb1cab2ff2d534d
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.first-voice-20261210"
fix="$base/jacob_followup_capture"
guard="$stage/v2-guardian-r4diag.sh"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
ctl_backup="$ctl.before-followup-gate-fix.sh"
bin_backup="$fix.before-followup-gate-fix"
new_ctl="$ctl.followup-gate.new"
new_bin="$fix.followup-gate.new"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-followup-capture-r4fix-20261210/jacob_followup_capture" \
 -o "$tmp/followup.elf" || fail public_release_download
[ "$(sha256sum "$tmp/followup.elf" | cut -d ' ' -f 1)" = "$newsha" ] || fail release_binary_sha
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/aaac7dd10fac2bb6ceebcde8d903c28088d815c7/r4diag/patch_followup_digest.py" \
 -o "$tmp/patch.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch.py")" = "76ef48b80b052911dedb052fb01a372364cd8691" ] || fail patcher_sha
echo R4DIAG_FOLLOWFIX_SIGNED_RELEASE_ELF_AND_PATCHER_VERIFIED
bash "$home/r4diag-phone.sh" --verify || fail original_diag_not_valid

remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  [ -f '$fix' ] && [ ! -L '$fix' ] && [ -x '$fix' ];
  [ \"\$(sha256sum '$fix' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -f '$oldr4' ] && [ ! -L '$oldr4' ];
  [ \"\$(sha256sum '$oldr4' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ -f '$trial/exit' ] && [ -f '$trial/restored' ] && [ -f '$trial/guardian-finished' ];
  [ ! -e '$trial/client.json' ] && [ ! -L '$trial/client.json' ];
  [ -f '$trial/controller.log' ] && [ ! -L '$trial/controller.log' ];
  grep -Fxq 'JACOB_DIALOGUE_TURNS_COMPLETED=1' '$trial/controller.log';
  grep -Fxq 'JACOB_V2_RESTORE=confirmed' '$trial/controller.log';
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
remote "sh -s -- '$stage' '$origsha' '$patchedsha' '$oldsha' '$newsha'" <<'REMOTE_COMMIT'
set -eu
umask 077
stage=$1; origsha=$2; patchedsha=$3; oldsha=$4; newsha=$5
bin="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.first-voice-20261210"
fix="$bin/jacob_followup_capture"
ctl_backup="$ctl.before-followup-gate-fix.sh"
bin_backup="$fix.before-followup-gate-fix"
new_ctl="$ctl.followup-gate.new"
new_bin="$fix.followup-gate.new"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
stock(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock || { echo R4DIAG_FOLLOWFIX_REFUSED_STOCK_DOWN;exit 1; }
[ "$(sha "$ctl")" = "$origsha" ] && [ "$(sha "$fix")" = "$oldsha" ] &&
[ "$(sha "$oldr4")" = "$oldsha" ] &&
[ "$(sha "$new_bin")" = "$newsha" ] && [ "$(sha "$new_ctl")" = "$patchedsha" ] &&
[ -f "$trial/restored" ] && [ -f "$trial/guardian-finished" ] &&
[ -f "$trial/exit" ] && [ ! -e "$saved" ] && [ ! -e "$trial/client.json" ] &&
[ ! -e "$ctl_backup" ] && [ ! -e "$bin_backup" ] || {
 echo R4DIAG_FOLLOWFIX_REFUSED_CHANGED_STATE;exit 1;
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
[ "$(sha "$oldr4")" = "$oldsha" ] &&
sh -n "$ctl" && stock || {
 echo R4DIAG_FOLLOWFIX_REFUSED_VALIDATION;exit 1;
}
# Archive is LAST, preserving the completed one-turn log and only then
# allowing the owner to initiate a new voice trial.
mv "$trial" "$saved"
[ -f "$saved/controller.log" ] && [ -f "$saved/restored" ] &&
[ ! -e "$trial" ] && stock || {
 echo R4DIAG_FOLLOWFIX_REFUSED_ARCHIVE_VALIDATION;exit 1;
}
committed=yes
echo R4DIAG_FOLLOWFIX_OLD_ONE_TURN_ARCHIVED
echo R4DIAG_FOLLOWFIX_NEW_WAKEFREE_BINARY_INSTALLED
echo R4DIAG_FOLLOWFIX_CONTROLLER_SHA_PIN_INSTALLED
echo R4DIAG_FOLLOWFIX_ORIGINAL_R4_ELF_UNTOUCHED
echo R4DIAG_FOLLOWFIX_ALICE_STOCK_UNTOUCHED
REMOTE_COMMIT

bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify
echo R4DIAG_FOLLOWFIX_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_FOLLOWFIX_NO_VOICE_RUN
