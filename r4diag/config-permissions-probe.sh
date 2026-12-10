#!/bin/sh
# Diagnosis only. Never reads or prints cloud config; never stops stock Alice.
set -eu
umask 077
stage=$1
case "$stage" in /dev/shm/jacob-frontend.*) ;; *) echo R4DIAG_PROBE_BAD_STAGE; exit 2 ;; esac
printf "%s\n" "$stage" | grep -Eq "^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$" || exit 2
trial="$stage/v2-dialogue-trial-r4diag"
if pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; then
  echo R4DIAG_PROBE_STOCK_RUNNING=yes
else
  echo R4DIAG_PROBE_STOCK_RUNNING=no
  exit 1
fi
[ -d "$trial" ] && [ ! -L "$trial" ] || { echo R4DIAG_PROBE_TRIAL_DIR_MISSING; exit 1; }
if [ -f "$trial/controller.log" ] && grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' "$trial/controller.log"; then
  echo R4DIAG_PROBE_CONFIG_FAIL_LOG=yes
else
  echo R4DIAG_PROBE_CONFIG_FAIL_LOG=no
fi
for marker in armed stock-stop-attempted exit restored client.json guardian-armed; do
  if [ -e "$trial/$marker" ]; then v=yes; else v=no; fi
  echo "R4DIAG_PROBE_$(echo "$marker" | tr '[:lower:].-' '[:upper:]__')=$v"
done
printf 'R4DIAG_PROBE_TRIAL_MODE='
LC_ALL=C ls -ld "$trial" | awk 'NR==1 {print $1}'
probe="$stage/.r4diag-perm-probe.$$"
[ ! -e "$probe" ] && [ ! -L "$probe" ] || exit 1
trap 'rm -f "$probe"' EXIT HUP INT TERM
: > "$probe"
chmod 600 "$probe"
printf 'R4DIAG_PROBE_TESTFILE_MODE='
LC_ALL=C ls -ld "$probe" | awk 'NR==1 {print $1}'
if LC_ALL=C ls -ld "$probe" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'; then
  echo R4DIAG_PROBE_EXACT_OLD_CHECK=PASS
else
  echo R4DIAG_PROBE_EXACT_OLD_CHECK=FAIL
fi
if command -v stat >/dev/null 2>&1; then
  printf 'R4DIAG_PROBE_STAT_MODE='
  stat -c '%a:%F' "$probe" 2>/dev/null || echo unavailable
else
  echo R4DIAG_PROBE_STAT_MODE=unavailable
fi
if command -v setsid >/dev/null 2>&1; then
  if setsid sh -c 'LC_ALL=C ls -ld "$1" | awk '\''NR==1 {ok=($1=="-rw-------")} END {exit !ok}'\''' sh "$probe" >/dev/null 2>&1; then
    echo R4DIAG_PROBE_DETACHED_SHELL_CHECK=PASS
  else
    echo R4DIAG_PROBE_DETACHED_SHELL_CHECK=FAIL
  fi
else
  echo R4DIAG_PROBE_DETACHED_SHELL_CHECK=not_available
fi
echo R4DIAG_PROBE_COMPLETED_STOCK_UNTOUCHED
