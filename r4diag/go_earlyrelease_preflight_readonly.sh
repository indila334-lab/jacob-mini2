#!/data/data/com.termux/files/usr/bin/bash
# Non-mutating read-only diagnostic for GOEARLY R4diag preflight (no install).
# Reports each independent predicate as pass/fail, NEVER any content, device
# secrets, log text, paths, or credentials. Existing staged trial untouched.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--check-only" ] || { echo "usage: --check-only"; exit 2; }
fail(){ echo "R4DIAG_GOEARLY_DIAG_ERROR=$1"; exit 1; }
home="$HOME/jacob-r4diag"
[ -d "$home" ] && [ ! -L "$home" ] || fail phone_package_not_safe
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail unrecognized_stage
[ -f "$HOME/alice-mini2-phone" ] && [ ! -L "$HOME/alice-mini2-phone" ] || fail missing_ssh_identity
command -v ssh >/dev/null || fail no_ssh
echo R4DIAG_GOEARLY_DIAG_READ_ONLY=yes
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
  -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 \
  "sh -s -- '$stage'" <<'REMOTE'
set -eu
stage=$1
base="$stage/v2-binaries-r4diag"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
guard="$stage/v2-guardian-r4diag.sh"
fix="$base/jacob-auto-connector-arm"
oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"
raw="$base/jacob_followup_capture"
saved="$stage/v2-dialogue-trial-r4diag.pre-goearly-20261211"
new_bin="$fix.goearly-20261211.new"
new_ctl="$ctl.goearly-20261211.new"
ctl_backup="$ctl.before-goearly-20261211.sh"
bin_backup="$fix.before-goearly-20261211"
oldsha=22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5
rawsha=d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3
failcount=0
count=0
check(){
  name=$1; shift
  count=$((count+1))
  if "$@" >/dev/null 2>&1; then
    printf 'R4DIAG_GOEARLY_CHECK_PASS=%s\n' "$name"
  else
    printf 'R4DIAG_GOEARLY_CHECK_FAIL=%s\n' "$name"
    failcount=$((failcount+1))
  fi
}
regular(){ [ -f "$1" ] && [ ! -L "$1" ]; }
executable_regular(){ regular "$1" && [ -x "$1" ]; }
directory_regular(){ [ -d "$1" ] && [ ! -L "$1" ]; }
not_existing(){ [ ! -e "$1" ] && [ ! -L "$1" ]; }
pinned(){
  regular "$1" && [ "$(sha256sum "$1" | cut -d ' ' -f 1)" = "$2" ]
}
pinned_executable(){ executable_regular "$1" && pinned "$1" "$2"; }
testctl(){ regular "$1" && sh -n "$1"; }
check stock_maind pidof maind
check stock_quasar_launcher2 pidof quasar_launcher2
check r4diag_controller_syntax testctl "$ctl"
check r4diag_guard_syntax testctl "$guard"
check go_connector_file executable_regular "$fix"
check go_connector_sha pinned_executable "$fix" "$oldsha"
check original_r4_go_file regular "$oldr4"
check original_r4_go_sha pinned "$oldr4" "$oldsha"
check current_rawdiag_file executable_regular "$raw"
check current_rawdiag_sha pinned "$raw" "$rawsha"
check last_trial_directory directory_regular "$trial"
check last_trial_exit regular "$trial/exit"
check last_trial_restored regular "$trial/restored"
check last_trial_guardian_finished regular "$trial/guardian-finished"
check no_client_json not_existing "$trial/client.json"
check last_controller_log regular "$trial/controller.log"
check last_failure_launcher grep -Fxq 'JACOB_CONVERSATION_ERROR=launcher_failed' "$trial/controller.log"
check last_failure_queue grep -Fxq 'JACOB_STREAM_ERROR=stream queue full' "$trial/controller.log"
check last_restore_receipt grep -Fxq 'JACOB_V2_RESTORE=stock_processes_and_config_verified' "$trial/controller.log"
check no_previous_archive not_existing "$saved"
check no_temp_binary not_existing "$new_bin"
check no_temp_controller not_existing "$new_ctl"
check no_existing_ctl_backup not_existing "$ctl_backup"
check no_existing_go_backup not_existing "$bin_backup"
printf 'R4DIAG_GOEARLY_CHECKS=%s\n' "$count"
printf 'R4DIAG_GOEARLY_FAILURE_COUNT=%s\n' "$failcount"
if [ "$failcount" -eq 0 ]; then
  echo R4DIAG_GOEARLY_PREFLIGHT=all_checks_pass
else
  echo R4DIAG_GOEARLY_PREFLIGHT=blocked_no_changes
fi
REMOTE
echo R4DIAG_GOEARLY_DIAG_COMPLETED_NO_CHANGES
