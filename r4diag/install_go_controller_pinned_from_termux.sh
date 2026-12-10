#!/data/data/com.termux/files/usr/bin/bash
# R2/R3/R4 baseline stage: rotate existing R4diag controller-pinned Go only
# binary with pinned ARMv7 Go and update its controller's exact hash.
# Preserve original R4, R3, first-turn capture, follow-up, playback, guardian, logs,
# firmware and stock Alice. Stage ONLY; --live is NEVER invoked.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
fail(){ echo "R4DIAG_GOPIN_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_pack_missing
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail invalid_stage
command -v curl >/dev/null && command -v python3 >/dev/null && command -v git >/dev/null || fail phone_tool_missing
oldsha='' # set from actual current R4diag Go; independently verified by active controller
rawsha=d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3
legacysha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5
newsha=1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-goearly-20261211"
fix="$base/jacob-auto-connector-arm"
guard="$stage/v2-guardian-r4diag.sh"
oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"
raw="$stage/v2-binaries-r4diag/jacob_followup_capture"
ctl_backup="$ctl.before-goearly-20261211.sh"
bin_backup="$fix.before-goearly-20261211"
new_ctl="$ctl.goearly-20261211.new"
new_bin="$fix.goearly-20261211.new"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-dialogue-connector-earlyrelease-20261211/jacob-auto-connector-arm" \
 -o "$tmp/connector.arm" || fail public_release_download
[ "$(sha256sum "$tmp/connector.arm" | cut -d ' ' -f 1)" = "$newsha" ] || fail release_binary_sha
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/da0738545bde89d3446a635747568eb0e86bd506/r4diag/patch_go_controller_current_pin.py" \
 -o "$tmp/patch.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch.py")" = "f1a7c69403d9bcb7a1818dc5de34ac7315f33a2f" ] || fail patcher_sha
echo R4DIAG_GOPIN_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED
bash "$home/r4diag-phone.sh" --verify || fail original_diag_not_valid
# R2/R3/R4's ACTUAL rule: installed Go must match its OWN controller pin.
# Never assume that the R4diag Go is byte-identical to legacy original R4.
# Read only the SHA-256 string, not firmware, configuration, client data or logs.
oldsha=$(remote "set -eu; [ -f '$fix' ] && [ -x '$fix' ] && [ ! -L '$fix' ]; sha256sum '$fix' | cut -d ' ' -f 1") || fail active_go_sha_unreadable
[[ "$oldsha" =~ ^[0-9a-f]{64}$ ]] || fail active_go_sha_invalid
if [ "$oldsha" = "$newsha" ]; then
  echo R4DIAG_GOPIN_NEW_GO_ALREADY_INSTALLED
  exit 0
fi
echo R4DIAG_GOPIN_CURRENT_SHA_READ_ONLY=verified
remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  [ -f '$fix' ] && [ ! -L '$fix' ] && [ -x '$fix' ];
  [ \"\$(sha256sum '$fix' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -f '$oldr4' ] && [ ! -L '$oldr4' ];
  [ \"\$(sha256sum '$oldr4' | cut -d ' ' -f 1)\" = '$legacysha' ];
  [ -f '$raw' ] && [ -x '$raw' ] && [ ! -L '$raw' ];
  [ \"\$(sha256sum '$raw' | cut -d ' ' -f 1)\" = '$rawsha' ];
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ -f '$trial/restored' ];
  [ ! -e '$trial/client.json' ] && [ ! -L '$trial/client.json' ];
  # R2/R3/R4 rule: a finished/restored trial is sufficient.
  # Never pin installation to the prior error's English log text.
  [ ! -e '$saved' ] && [ ! -L '$saved' ];
  [ ! -e '$new_bin' ] && [ ! -L '$new_bin' ];
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  [ ! -e '$ctl_backup' ] && [ ! -L '$ctl_backup' ];
  [ ! -e '$bin_backup' ] && [ ! -L '$bin_backup' ]" || fail remote_preflight_not_safe

remote "cat '$ctl'" > "$tmp/original.sh" || fail controller_read
origsha=$(sha256sum "$tmp/original.sh" | cut -d ' ' -f 1)
python3 "$tmp/patch.py" "$tmp/original.sh" "$tmp/patched.sh" "$oldsha" "$newsha" || fail unexpected_controller_version
sh -n "$tmp/patched.sh" || fail patched_syntax
patchedsha=$(sha256sum "$tmp/patched.sh" | cut -d ' ' -f 1)

# Stage both payloads while prior trial still blocks a new --live.
remote "set -eu; umask 077;
  [ ! -e '$new_bin' ] && [ ! -L '$new_bin' ];
  trap 'rm -f \"$new_bin\"' EXIT;
  cat > '$new_bin';
  [ \"\$(sha256sum '$new_bin' | cut -d ' ' -f 1)\" = '$newsha' ];
  chmod 700 '$new_bin'; trap - EXIT" < "$tmp/connector.arm" || fail stage_binary
remote "set -eu; umask 077;
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  trap 'rm -f \"$new_ctl\"' EXIT;
  cat > '$new_ctl';
  [ \"\$(sha256sum '$new_ctl' | cut -d ' ' -f 1)\" = '$patchedsha' ];
  sh -n '$new_ctl'; chmod 700 '$new_ctl'; trap - EXIT" < "$tmp/patched.sh" || fail stage_controller

# Remote commit is fail-closed and compensates an interrupted swap.
remote "sh -s -- '$stage' '$origsha' '$patchedsha' '$oldsha' '$newsha' '$legacysha' '$rawsha'" <<'REMOTE_COMMIT'
set -eu
umask 077
stage=$1; origsha=$2; patchedsha=$3; oldsha=$4; newsha=$5; legacysha=$6; rawsha=$7
bin="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-goearly-20261211"
fix="$bin/jacob-auto-connector-arm"
ctl_backup="$ctl.before-goearly-20261211.sh"
bin_backup="$fix.before-goearly-20261211"
new_ctl="$ctl.goearly-20261211.new"
new_bin="$fix.goearly-20261211.new"
oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"
raw="$stage/v2-binaries-r4diag/jacob_followup_capture"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
stock(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock || { echo R4DIAG_GOPIN_REFUSED_STOCK_DOWN;exit 1; }
[ "$(sha "$ctl")" = "$origsha" ] && [ "$(sha "$fix")" = "$oldsha" ] &&
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$raw")" = "$rawsha" ] &&
[ "$(sha "$new_bin")" = "$newsha" ] && [ "$(sha "$new_ctl")" = "$patchedsha" ] &&
[ -f "$trial/restored" ] && [ ! -e "$saved" ] && [ ! -e "$trial/client.json" ] &&
[ ! -e "$ctl_backup" ] && [ ! -e "$bin_backup" ] || {
 echo R4DIAG_GOPIN_REFUSED_CHANGED_STATE;exit 1;
}
cp -p "$ctl" "$ctl_backup" || exit 1
ln "$fix" "$bin_backup" || exit 1
committed=no
rollback(){
 if [ "$committed" = no ]; then
   # If archiving the previous trial partly succeeded, put it back too.
   # The earlier trial remains blocked until all checks pass.
   if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi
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
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$raw")" = "$rawsha" ] &&
sh -n "$ctl" && stock || {
 echo R4DIAG_GOPIN_REFUSED_VALIDATION;exit 1;
}
# Archive is LAST, preserving the completed one-turn log and only then
# allowing the owner to initiate a new voice trial.
mv "$trial" "$saved"
[ -f "$saved/restored" ] &&
[ ! -e "$trial" ] && stock || {
 echo R4DIAG_GOPIN_REFUSED_ARCHIVE_VALIDATION;exit 1;
}
committed=yes
echo R4DIAG_GOPIN_OLD_ONE_TURN_ARCHIVED
echo R4DIAG_GOPIN_NEW_GO_CONNECTOR_INSTALLED
echo R4DIAG_GOPIN_CONTROLLER_SHA_PIN_INSTALLED
echo R4DIAG_GOPIN_ORIGINAL_R4_GO_UNTOUCHED
echo R4DIAG_GOPIN_ALICE_STOCK_UNTOUCHED
REMOTE_COMMIT

bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify
echo R4DIAG_GOPIN_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_GOPIN_NO_VOICE_RUN
