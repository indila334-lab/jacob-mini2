#!/data/data/com.termux/files/usr/bin/bash
# R4diag no LOCAL amplitude gate for follow-up ONLY: forward PCM after READY.
# Stage only an exact ELF and change one controller SHA; DO NOT touch first
# capture, Go, playback, guardian, original R3/R4 or stock Alice. User-initiated
# --live will forward bounded background audio during second listening window.
# Preserve original R4, R3, first-turn capture, Go, playback, guardian, logs,
# firmware and stock Alice. Stage ONLY; --live is NEVER invoked.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
fail(){ echo "R4DIAG_NOGATE_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_pack_missing
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail invalid_stage
command -v curl >/dev/null && command -v python3 >/dev/null && command -v git >/dev/null || fail phone_tool_missing
oldsha=8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795
firstsha=b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c
gosha=87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a
legacysha=4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e
newsha=76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-nogate-20261211"
fix="$base/jacob_followup_capture"
guard="$stage/v2-guardian-r4diag.sh"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
ctl_backup="$ctl.before-nogate-20261211.sh"
bin_backup="$fix.before-nogate-20261211"
new_ctl="$ctl.nogate-20261211.new"
new_bin="$fix.nogate-20261211.new"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-followup-no-local-gate-20261211/jacob_followup_capture" \
 -o "$tmp/followup.elf" || fail public_release_download
[ "$(sha256sum "$tmp/followup.elf" | cut -d ' ' -f 1)" = "$newsha" ] || fail release_binary_sha
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/8119176a44b60692dad900c5b5847170a13cf28d/r4diag/patch_followup_controller_current_pin.py" \
 -o "$tmp/patch.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch.py")" = "a353f5b102063b5959180e7edee2d74750bcbc0c" ] || fail patcher_sha
echo R4DIAG_NOGATE_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED
bash "$home/r4diag-phone.sh" --verify || fail original_diag_not_valid
# No redundant phone-prompt text check; existing R2/R3/R4 --verify is authoritative.
remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  [ -f '$fix' ] && [ ! -L '$fix' ] && [ -x '$fix' ];
  [ \"\$(sha256sum '$fix' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -f '$oldr4' ] && [ ! -L '$oldr4' ];
  [ -f '$base/jacob_stream_capture' ] && [ -x '$base/jacob_stream_capture' ] && [ ! -L '$base/jacob_stream_capture' ];
  [ \"\$(sha256sum '$base/jacob_stream_capture' | cut -d ' ' -f 1)\" = '$firstsha' ];
  [ -f '$base/jacob-auto-connector-arm' ] && [ ! -L '$base/jacob-auto-connector-arm' ];
  [ \"\$(sha256sum '$base/jacob-auto-connector-arm' | cut -d ' ' -f 1)\" = '$gosha' ];
  [ \"\$(sha256sum '$oldr4' | cut -d ' ' -f 1)\" = '$legacysha' ];
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ -f '$trial/restored' ];
  [ ! -e '$trial/client.json' ] && [ ! -L '$trial/client.json' ];
  # R2/R3/R4 already verified restoration; do not require specific old log text.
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
  chmod 700 '$new_bin'; trap - EXIT" < "$tmp/followup.elf" || fail stage_binary
remote "set -eu; umask 077;
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  trap 'rm -f \"$new_ctl\"' EXIT;
  cat > '$new_ctl';
  [ \"\$(sha256sum '$new_ctl' | cut -d ' ' -f 1)\" = '$patchedsha' ];
  sh -n '$new_ctl'; chmod 700 '$new_ctl'; trap - EXIT" < "$tmp/patched.sh" || fail stage_controller

# Remote commit is fail-closed and compensates an interrupted swap.
remote "sh -s -- '$stage' '$origsha' '$patchedsha' '$oldsha' '$newsha' '$legacysha' '$gosha' '$firstsha'" <<'REMOTE_COMMIT'
set -eu
umask 077
stage=$1; origsha=$2; patchedsha=$3; oldsha=$4; newsha=$5; legacysha=$6; gosha=$7; firstsha=$8
bin="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-nogate-20261211"
fix="$bin/jacob_followup_capture"
ctl_backup="$ctl.before-nogate-20261211.sh"
bin_backup="$fix.before-nogate-20261211"
new_ctl="$ctl.nogate-20261211.new"
new_bin="$fix.nogate-20261211.new"
oldr4="$stage/v2-binaries-r4/jacob_followup_capture"
go="$stage/v2-binaries-r4diag/jacob-auto-connector-arm"
first="$stage/v2-binaries-r4diag/jacob_stream_capture"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
stock(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock || { echo R4DIAG_NOGATE_REFUSED_STOCK_DOWN;exit 1; }
[ "$(sha "$ctl")" = "$origsha" ] && [ "$(sha "$fix")" = "$oldsha" ] &&
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$go")" = "$gosha" ] && [ "$(sha "$first")" = "$firstsha" ] &&
[ "$(sha "$new_bin")" = "$newsha" ] && [ "$(sha "$new_ctl")" = "$patchedsha" ] &&
[ -f "$trial/restored" ] && [ ! -e "$saved" ] && [ ! -e "$trial/client.json" ] &&
[ ! -e "$ctl_backup" ] && [ ! -e "$bin_backup" ] || {
 echo R4DIAG_NOGATE_REFUSED_CHANGED_STATE;exit 1;
}
cp -p "$ctl" "$ctl_backup" || exit 1
ln "$fix" "$bin_backup" || exit 1
committed=no
rollback(){
 if [ "$committed" = no ]; then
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
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$go")" = "$gosha" ] && [ "$(sha "$first")" = "$firstsha" ] &&
sh -n "$ctl" && stock || {
 echo R4DIAG_NOGATE_REFUSED_VALIDATION;exit 1;
}
# Archive is LAST, preserving the completed one-turn log and only then
# allowing the owner to initiate a new voice trial.
mv "$trial" "$saved"
[ -f "$saved/restored" ] &&
[ ! -e "$trial" ] && stock || {
 echo R4DIAG_NOGATE_REFUSED_ARCHIVE_VALIDATION;exit 1;
}
committed=yes
echo R4DIAG_NOGATE_OLD_ONE_TURN_ARCHIVED
echo R4DIAG_NOGATE_NEW_NO_LOCAL_VOLUME_GATE_BINARY_INSTALLED
echo R4DIAG_NOGATE_CONTROLLER_SHA_PIN_INSTALLED
echo R4DIAG_NOGATE_ORIGINAL_R4_ELF_UNTOUCHED
echo R4DIAG_NOGATE_ALICE_STOCK_UNTOUCHED
REMOTE_COMMIT

bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify
echo R4DIAG_NOGATE_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_NOGATE_NO_VOICE_RUN
