#!/bin/sh
# Check the ACTUAL R4diag client.json metadata only (never its contents).
# Does not change Quasar, trial, credentials or binaries.
set -eu
[ "$#" -eq 1 ] || exit 2
stage=$1
case "$stage" in /dev/shm/jacob-frontend.*) ;; *) exit 2;; esac
suffix=\${stage#/dev/shm/jacob-frontend.}
case "$suffix" in ''|*[!A-Za-z0-9]*) exit 2;; esac
trial="$stage/v2-dialogue-trial-r4diag"
client="$trial/client.json"
if pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; then
 echo R4DIAG_STOCK_UP=yes
else
 echo R4DIAG_STOCK_UP=no
 exit 1
fi
[ -d "$trial" ] && [ ! -L "$trial" ] || { echo R4DIAG_TRIAL_MISSING;exit 1; }
for marker in armed stock-stop-attempted exit restored guardian-armed; do
 if [ -e "$trial/$marker" ]; then value=yes; else value=no; fi
 case "$marker" in
  armed) echo "R4DIAG_ARMED=$value";;
  stock-stop-attempted) echo "R4DIAG_STOCK_STOP_ATTEMPTED=$value";;
  exit) echo "R4DIAG_EXIT_MARKER=$value";;
  restored) echo "R4DIAG_RESTORED=$value";;
  guardian-armed) echo "R4DIAG_GUARDIAN_ARMED=$value";;
 esac
done
if [ -L "$client" ]; then echo R4DIAG_ACTUAL_CLIENT_SYMLINK=yes; else echo R4DIAG_ACTUAL_CLIENT_SYMLINK=no; fi
if [ -f "$client" ]; then echo R4DIAG_ACTUAL_CLIENT_REGULAR=yes; else echo R4DIAG_ACTUAL_CLIENT_REGULAR=no; fi
if [ -r "$client" ]; then echo R4DIAG_ACTUAL_CLIENT_READABLE=yes; else echo R4DIAG_ACTUAL_CLIENT_READABLE=no; fi
if [ -e "$client" ]; then
 mode=$(LC_ALL=C ls -ld "$client" | awk 'NR==1 {print $1}')
 echo "R4DIAG_ACTUAL_CLIENT_MODE=$mode"
 if LC_ALL=C ls -ld "$client" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'; then
  echo R4DIAG_ACTUAL_PRIVATE_CONFIG_CHECK=PASS
 else
  echo R4DIAG_ACTUAL_PRIVATE_CONFIG_CHECK=FAIL
 fi
 echo R4DIAG_ACTUAL_CLIENT_BYTES=$(wc -c < "$client" | tr -d ' ')
else
 echo R4DIAG_ACTUAL_CLIENT_ABSENT=yes
fi
if [ -f "$trial/controller.log" ]; then
 if grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' "$trial/controller.log"; then
  echo R4DIAG_CONFIG_ERROR_IN_LOG=yes
 else
  echo R4DIAG_CONFIG_ERROR_IN_LOG=no
 fi
fi
if [ -e "$trial/stock-stop-attempted" ]; then
 echo R4DIAG_STOCK_STOP_ATTEMPTED_UNEXPECTED
 exit 1
fi
echo R4DIAG_READONLY_INSPECTION_COMPLETED
