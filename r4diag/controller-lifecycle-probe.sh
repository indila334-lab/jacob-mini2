#!/bin/sh
# R4diag read-only lifecycle + actual client permission test in a new setsid shell.
# Never prints/opens actual credentials, never alters Quasar, trial or hardware.
set -eu
[ "$#" -eq 1 ] || exit 2
stage=$1
printf '%s\n' "$stage" | grep -Eq '^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$' || exit 2
trial="$stage/v2-dialogue-trial-r4diag"
client="$trial/client.json"
ctl="$stage/v2-dialogue-trial-r4diag.sh"
if pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; then
 echo R4DIAG_LIFECYCLE_STOCK_UP=yes
else
 echo R4DIAG_LIFECYCLE_STOCK_UP=no
 exit 1
fi
[ -d "$trial" ] && [ ! -L "$trial" ] || exit 1
[ -f "$ctl" ] && [ ! -L "$ctl" ] && sh -n "$ctl" || exit 1
grep -Fq 'd="$stage/v2-dialogue-trial-r4diag"' "$ctl" || {
 echo R4DIAG_LIFECYCLE_CONTROLLER_TRIAL_PATH=MISMATCH; exit 1;
}
echo R4DIAG_LIFECYCLE_CONTROLLER_TRIAL_PATH=MATCH
if [ -e "$trial/stock-stop-attempted" ]; then
 echo R4DIAG_LIFECYCLE_STOP_MARKER=UNEXPECTED
 exit 1
fi
echo R4DIAG_LIFECYCLE_STOP_MARKER=absent
for marker in client.json armed exit guardian-armed guardian-finished; do
 if [ -e "$trial/$marker" ]; then v=yes; else v=no; fi
 case "$marker" in
  client.json) echo "R4DIAG_LIFECYCLE_CLIENT_PRESENT=$v";;
  armed) echo "R4DIAG_LIFECYCLE_ARMED=$v";;
  exit) echo "R4DIAG_LIFECYCLE_EXIT=$v";;
  guardian-armed) echo "R4DIAG_LIFECYCLE_GUARDIAN_ARMED=$v";;
  guardian-finished) echo "R4DIAG_LIFECYCLE_GUARDIAN_FINISHED=$v";;
 esac
done
# This is an actual new setsid shell that performs the original permission
# contract on the REAL client path, not on a dummy 0600 file.
if command -v setsid >/dev/null 2>&1; then
 setsid sh -s -- "$client" <<'CHILD'
set -eu
c=$1
if [ -f "$c" ] && [ ! -L "$c" ] &&
  LC_ALL=C ls -ld "$c" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'; then
 echo R4DIAG_LIFECYCLE_REAL_CLIENT_IN_SETSID=PASS
else
 echo R4DIAG_LIFECYCLE_REAL_CLIENT_IN_SETSID=FAIL
fi
CHILD
else
 echo R4DIAG_LIFECYCLE_REAL_CLIENT_IN_SETSID=unavailable
fi
# No raw logs. Only allow-listed marker lines and flags, never tokens/audio.
log="$trial/controller.log"
if [ -f "$log" ] && [ ! -L "$log" ]; then
 echo R4DIAG_LIFECYCLE_LOG_PRESENT=yes
 if grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' "$log"; then
  echo R4DIAG_LIFECYCLE_CONFIG_FAIL_IN_LOG=yes
 else
  echo R4DIAG_LIFECYCLE_CONFIG_FAIL_IN_LOG=no
 fi
 if grep -Fq 'JACOB_V2_STOCK_STOPPED=yes' "$log"; then
  echo R4DIAG_LIFECYCLE_STOPPED_IN_LOG=yes
 else
  echo R4DIAG_LIFECYCLE_STOPPED_IN_LOG=no
 fi
 for m in 'JACOB_CONVERSATION_ERROR=config_permissions' \
          'JACOB_CONVERSATION_ERROR=detached_guard_not_verified' \
          'JACOB_CONVERSATION_ERROR=stock_not_ready' \
          'JACOB_CONVERSATION_ERROR=earlier_restoration_not_verified' \
          'JACOB_CONVERSATION_ERROR=controller_not_armed'; do
  n=$(grep -Fxc "$m" "$log" || true)
  echo "R4DIAG_LIFECYCLE_LOG_COUNT:$m:$n"
 done
fi
echo R4DIAG_LIFECYCLE_READ_ONLY_DONE
