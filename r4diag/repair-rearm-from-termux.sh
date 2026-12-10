#!/data/data/com.termux/files/usr/bin/bash
# One owner-initiated staged R4diag repair: fix detached child route, archive
# the most recent failed pre-stop trial, preserve BOTH earlier private logs.
# NEVER launches a trial, plays sound, kills/stops stock or changes firmware.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--repair-only" ] || {
 echo 'usage: bash repair-rearm-from-termux.sh --repair-only';exit 2;
}
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] ||
 { echo R4DIAG_REPAIR_BAD_STAGE;exit 2; }
dir="$HOME/jacob-r4diag"
[ -d "$dir" ] && [ ! -L "$dir" ] || exit 2
commit=32205118a952ac770849f893b7ba4e9dd78b53bd
url="https://raw.githubusercontent.com/indila334-lab/jacob-mini2/$commit/r4diag"
remote() {
  ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
fail(){ echo "R4DIAG_REPAIR_ERROR=$1";exit 1; }
command -v curl >/dev/null && command -v git >/dev/null && command -v python3 >/dev/null ||
 fail missing_phone_prerequisites
download_pinned() {
 local name=$1 expected=$2 out="$dir/$1" temp="$dir/.$1.fetching.$$"
 [ ! -e "$temp" ] && [ ! -L "$temp" ] || fail stale_temporary_file
 trap 'rm -f "$temp"' RETURN
 curl --fail --location --silent --show-error --retry 2 --max-time 40 \
  "$url/$name" -o "$temp" || fail "download_$name"
 [ "$(git hash-object "$temp")" = "$expected" ] || fail "hash_$name"
 [ ! -L "$out" ] || fail "symlink_$name"
 mv -f "$temp" "$out" || fail "save_$name"
 trap - RETURN
}
download_pinned "fix_detached_target.py" "a4227f4b10f3826f499f562c6ae00554e4f65c7b"
download_pinned "stage_fixed_detached_target.sh" "a9c1193b6924b232a8ec771771984ddf55abbe36"
download_pinned "archive-legacy-child-trial.sh" "daa5f6946737a2219e7cabace098b051fc69aed0"
bash -n "$dir/stage_fixed_detached_target.sh" || fail stage_syntax
sh -n "$dir/archive-legacy-child-trial.sh" || fail archive_syntax
echo R4DIAG_REPAIR_PINNED_SCRIPTS_VERIFIED

# This command verifies staging, stock, and payloads, with no microphone action.
bash "$dir/r4diag-phone.sh" --verify || fail earlier_r4diag_integrity
bash "$dir/stage_fixed_detached_target.sh" --stage-only ||
 fail corrected_child_stage_failed

# Only after the fix is verified on the device, archive the new failed folder
# to a DIFFERENT private name than the original first failure.
remote "sh -s -- '$stage'" < "$dir/archive-legacy-child-trial.sh" ||
 fail legacy_failure_archive_refused
echo R4DIAG_REPAIR_AND_ARCHIVE_COMPLETE
echo R4DIAG_NO_VOICE_TEST_PERFORMED
