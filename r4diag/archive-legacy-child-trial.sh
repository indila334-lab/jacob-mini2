#!/bin/sh
# Archive only the FAILED R4diag pre-stop trial, without printing client.json.
# Separate owner-initiated preparation. Does NOT launch, stop, signal or
# restart Alice. Refuses any active/armed/stopped experiment.
set -eu
umask 077
[ "$#" -eq 1 ] || { echo R4DIAG_ARCHIVE_BAD_ARGS;exit 2; }
stage=$1
printf '%s\n' "$stage" | grep -Eq '^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$' ||
  { echo R4DIAG_ARCHIVE_BAD_STAGE;exit 2; }
trial="$stage/v2-dialogue-trial-r4diag"
saved="$stage/v2-dialogue-trial-r4diag.failed-legacy-child-20261210"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
ctl_old="$ctl.before-config-probe.sh"
ctl_wrong="$ctl.before-detached-target-fix.sh"
guard="$stage/v2-guardian-r4diag.sh"

abort(){ echo "R4DIAG_ARCHIVE_REFUSED=$1";exit 1; }
stock_up(){ pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock_up || abort stock_not_running
[ -d "$stage" ] && [ ! -L "$stage" ] || abort stage_invalid
[ -d "$trial" ] && [ ! -L "$trial" ] || abort trial_invalid
[ ! -e "$saved" ] && [ ! -L "$saved" ] || abort archive_already_exists
[ -f "$ctl" ] && [ ! -L "$ctl" ] && sh -n "$ctl" || abort controller_invalid
[ -f "$ctl_old" ] && [ ! -L "$ctl_old" ] && sh -n "$ctl_old" || abort controller_backup_missing
[ -f "$ctl_wrong" ] && [ ! -L "$ctl_wrong" ] && sh -n "$ctl_wrong" || abort wrong_child_backup_missing
grep -Fq 'JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4diag.sh" detached "$stage"' "$ctl" || abort fixed_child_route_missing
! grep -Fq 'JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage"' "$ctl" || abort old_child_route_still_active
grep -Fq 'JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage"' "$ctl_wrong" || abort wrong_child_backup_not_as_expected
[ -f "$guard" ] && [ ! -L "$guard" ] && sh -n "$guard" || abort guardian_invalid
grep -Fq 'R4DIAG_CONFIG_FAIL_CONTEXT' "$ctl" || abort instrumented_controller_missing
grep -Fq 'GUARDIAN_STOCK_RESTORED=confirmed' "$guard" || abort autonomous_guardian_missing
[ -f "$trial/controller.log" ] && [ ! -L "$trial/controller.log" ] ||
  abort previous_log_missing
grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' "$trial/controller.log" ||
  abort unexpected_previous_error
[ -f "$trial/client.json" ] && [ ! -L "$trial/client.json" ] ||
  abort original_client_missing
if ! LC_ALL=C ls -ld "$trial" | awk 'NR==1{ok=($1=="drwx------")}END{exit !ok}'; then
  abort trial_directory_not_private
fi
if ! LC_ALL=C ls -ld "$trial/client.json" |
     awk 'NR==1{ok=($1=="-rw-------")}END{exit !ok}'; then
  abort client_not_private
fi
for m in armed stock-stop-attempted guardian-armed launcher.owner \
         guardian-finished exit restored guardian-request-lock guardian-restore-lock; do
  [ ! -e "$trial/$m" ] && [ ! -L "$trial/$m" ] ||
    abort active_or_completed_trial_marker
done

# Cross-check for the old controller/guardian subprocess, not just markers.
# /proc cmdline values are NEVER printed. No killing of any process.
for pc in /proc/[0-9]*/cmdline; do
  [ -r "$pc" ] || continue
  if tr '\000' '\n' < "$pc" 2>/dev/null |
     grep -Fqx -e "$ctl" -e "$guard"; then
    abort related_process_still_alive
  fi
done
# This is a same-tmpfs atomic rename of the *entire* previous folder,
# including its private client.json. No token is copied to GitHub or stdout.
stock_up || abort stock_changed_before_archive
[ ! -e "$trial/stock-stop-attempted" ] || abort stock_stop_marker_appeared
mv "$trial" "$saved" || abort atomic_rename_failed
[ ! -e "$trial" ] && [ -d "$saved" ] &&
  [ -f "$saved/controller.log" ] && [ -f "$saved/client.json" ] ||
  abort post_rename_contract
stock_up || abort stock_changed_after_archive
echo R4DIAG_LEGACY_CHILD_FAILURE_ARCHIVED_PRIVATE
echo R4DIAG_FIXED_CONTROLLER_READY_FOR_SEPARATE_OWNER_LIVE_TRIAL
echo R4DIAG_ALICE_STOCK_UNTOUCHED
