#!/data/data/com.termux/files/usr/bin/bash
# R4diag numeric-only first-turn six-lane mic probe: replace ONLY the first
# capture binary and its controller exact digest.
# Preserve original R4/R3, follow-up, Go, playback, guardian, logs,
# firmware and stock Alice. Stage ONLY; --live is NEVER invoked.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
fail(){ echo "R4DIAG_FIRSTMIC_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_pack_missing
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail invalid_stage
command -v curl >/dev/null && command -v python3 >/dev/null && command -v git >/dev/null || fail phone_tool_missing
oldsha='' # set from actual active first Rust binary, must agree with controller
gosha=87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a
legacysha='' # read-only R4 original first source digest
newsha=b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c
followsha=8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-firstmic-20261211"
fix="$base/jacob_stream_capture"
guard="$stage/v2-guardian-r4diag.sh"
oldr4="$stage/v2-binaries-r4/jacob_stream_capture"
ctl_backup="$ctl.before-firstmic-20261211.sh"
bin_backup="$fix.before-firstmic-20261211"
new_ctl="$ctl.firstmic-20261211.new"
new_bin="$fix.firstmic-20261211.new"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-firstmic-sixlanes-diag-20261211/jacob_stream_capture" \
 -o "$tmp/firstmic.elf" || fail public_release_download
[ "$(sha256sum "$tmp/firstmic.elf" | cut -d ' ' -f 1)" = "$newsha" ] || fail release_binary_sha
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/cb39ab564e7c22e82e2c61f6a166de81a7d32cd1/r4diag/patch_firstturn_controller_current_pin.py" \
 -o "$tmp/patch.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch.py")" = "cff7374f5ea7f5c4d6c170bf0c4e1003920f1772" ] || fail patcher_sha
echo R4DIAG_FIRSTMIC_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED
bash "$home/r4diag-phone.sh" --verify || fail original_diag_not_valid
oldsha=$(remote "set -eu; [ -f '$fix' ] && [ ! -L '$fix' ] && sha256sum '$fix' | cut -d ' ' -f 1") || fail current_first_binary_unreadable
legacysha=$(remote "set -eu; [ -f '$oldr4' ] && [ ! -L '$oldr4' ] && sha256sum '$oldr4' | cut -d ' ' -f 1") || fail original_r4_first_unreadable
[[ "$oldsha" =~ ^[0-9a-f]{64}$ && "$legacysha" =~ ^[0-9a-f]{64}$ && "$oldsha" != "$newsha" ]] || fail unexpected_current_first_sha
echo R4DIAG_FIRSTMIC_OLD_SHA_READ_ONLY=verified
# No redundant phone-prompt text check; existing R2/R3/R4 --verify is authoritative.
remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  [ -f '$fix' ] && [ ! -L '$fix' ] && [ -x '$fix' ];
  [ \"\$(sha256sum '$fix' | cut -d ' ' -f 1)\" = '$oldsha' ];
  [ -f '$oldr4' ] && [ ! -L '$oldr4' ];
  [ -f '$base/jacob-auto-connector-arm' ] && [ ! -L '$base/jacob-auto-connector-arm' ];
  [ \"\$(sha256sum '$base/jacob-auto-connector-arm' | cut -d ' ' -f 1)\" = '$gosha' ];
  [ -f '$base/jacob_followup_capture' ] && [ ! -L '$base/jacob_followup_capture' ];
  [ \"\$(sha256sum '$base/jacob_followup_capture' | cut -d ' ' -f 1)\" = '$followsha' ];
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
  chmod 700 '$new_bin'; trap - EXIT" < "$tmp/firstmic.elf" || fail stage_binary
remote "set -eu; umask 077;
  [ ! -e '$new_ctl' ] && [ ! -L '$new_ctl' ];
  trap 'rm -f \"$new_ctl\"' EXIT;
  cat > '$new_ctl';
  [ \"\$(sha256sum '$new_ctl' | cut -d ' ' -f 1)\" = '$patchedsha' ];
  sh -n '$new_ctl'; chmod 700 '$new_ctl'; trap - EXIT" < "$tmp/patched.sh" || fail stage_controller

# Remote commit is fail-closed and compensates an interrupted swap.
remote "sh -s -- '$stage' '$origsha' '$patchedsha' '$oldsha' '$newsha' '$legacysha' '$gosha' '$followsha'" <<'REMOTE_COMMIT'
set -eu
umask 077
stage=$1; origsha=$2; patchedsha=$3; oldsha=$4; newsha=$5; legacysha=$6; gosha=$7; followsha=$8
bin="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.pre-firstmic-20261211"
fix="$bin/jacob_stream_capture"
ctl_backup="$ctl.before-firstmic-20261211.sh"
bin_backup="$fix.before-firstmic-20261211"
new_ctl="$ctl.firstmic-20261211.new"
new_bin="$fix.firstmic-20261211.new"
oldr4="$stage/v2-binaries-r4/jacob_stream_capture"
go="$stage/v2-binaries-r4diag/jacob-auto-connector-arm"
followup="$stage/v2-binaries-r4diag/jacob_followup_capture"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
stock(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock || { echo R4DIAG_FIRSTMIC_REFUSED_STOCK_DOWN;exit 1; }
[ "$(sha "$ctl")" = "$origsha" ] && [ "$(sha "$fix")" = "$oldsha" ] &&
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$go")" = "$gosha" ] && [ "$(sha "$followup")" = "$followsha" ] &&
[ "$(sha "$new_bin")" = "$newsha" ] && [ "$(sha "$new_ctl")" = "$patchedsha" ] &&
[ -f "$trial/restored" ] && [ ! -e "$saved" ] && [ ! -e "$trial/client.json" ] &&
[ ! -e "$ctl_backup" ] && [ ! -e "$bin_backup" ] || {
 echo R4DIAG_FIRSTMIC_REFUSED_CHANGED_STATE;exit 1;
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
[ "$(sha "$oldr4")" = "$legacysha" ] && [ "$(sha "$go")" = "$gosha" ] && [ "$(sha "$followup")" = "$followsha" ] &&
sh -n "$ctl" && stock || {
 echo R4DIAG_FIRSTMIC_REFUSED_VALIDATION;exit 1;
}
# Archive is LAST, preserving the completed one-turn log and only then
# allowing the owner to initiate a new voice trial.
mv "$trial" "$saved"
[ -f "$saved/restored" ] &&
[ ! -e "$trial" ] && stock || {
 echo R4DIAG_FIRSTMIC_REFUSED_ARCHIVE_VALIDATION;exit 1;
}
committed=yes
echo R4DIAG_FIRSTMIC_OLD_ONE_TURN_ARCHIVED
echo R4DIAG_FIRSTMIC_NEW_FIRST_CAPTURE_BINARY_INSTALLED
echo R4DIAG_FIRSTMIC_CONTROLLER_SHA_PIN_INSTALLED
echo R4DIAG_FIRSTMIC_ORIGINAL_R4_ELF_UNTOUCHED
echo R4DIAG_FIRSTMIC_ALICE_STOCK_UNTOUCHED
REMOTE_COMMIT

bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify
echo R4DIAG_FIRSTMIC_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_FIRSTMIC_NO_VOICE_RUN
