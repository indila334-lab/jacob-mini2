#!/bin/sh
# R5-only auto-restoring guardian, cloned from VERIFIED R4diag guardian.
# Owner identity and bounded recovery, no R3/R4 writes.
# Watch mode is never a general service manager or firmware mutator.
set -eu
umask 077

identity() {
  case "${1:-}" in ''|*[!0-9]*) return 1;; esac
  [ "$1" -gt 1 ] || return 1
  line=$(cat "/proc/$1/stat" 2>/dev/null) || return 1
  rest=${line##*) }
  set -- $rest
  [ "$#" -ge 20 ] && [ "$1" != Z ] && [ "$1" != X ] || return 1
  shift 19
  printf '%s\n' "$1"
}
same() { [ -n "${2:-}" ] && [ "$(identity "$1" 2>/dev/null || true)" = "$2" ]; }
stock_up() { pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock_config() {
  [ -f "$root/.leon-voice-stock.cfg" ] && [ ! -L "$root/.leon-voice-stock.cfg" ] &&
  [ -f "$root/.leon-voice-stock.sha256" ] &&
  [ "$(cat "$root/.leon-voice-stock.sha256")" = "$(sha256sum "$root/.leon-voice-stock.cfg" | cut -d ' ' -f 1)" ] &&
  cmp -s "$root/quasar.cfg" "$root/.leon-voice-stock.cfg" &&
  [ ! -e "$root/.leon-voice-trial.pending" ] && [ ! -L "$root/.leon-voice-trial.pending" ]
}
request() {
  if mkdir "$d/guardian-request-lock" 2>/dev/null; then
    printf 'RECOVERY_REQUESTED=%s cleanup=%s\n' "$reason" "$cleanup" > "$d/guardian-request-lock/reason" || :
  fi
}
stop_owned_launcher() {
  [ -f "$d/launcher.owner" ] && [ ! -L "$d/launcher.owner" ] || return 0
  read -r target target_start < "$d/launcher.owner" || return 1
  case "$target:$target_start" in *[!0-9:]*|'') return 1;; esac
  [ -n "$target" ] && [ -n "$target_start" ] || return 1
  if same "$target" "$target_start"; then
    kill -TERM "$target" 2>/dev/null || return 1
    k=0
    while same "$target" "$target_start" && [ "$k" -lt 6 ]; do sleep 1; k=$((k+1)); done
    if same "$target" "$target_start"; then
      kill -KILL "$target" 2>/dev/null || return 1
      sleep 1
    fi
  fi
  ! same "$target" "$target_start"
}
case "${1:-}" in
 watch)
  [ "$#" -eq 5 ] || exit 2
  d=$2; pid=$3; token=$4; budget=$5
  case "$d" in /dev/shm/jacob-frontend.*/v2-dialogue-trial-r5) ;; *) exit 2;; esac
  prefix=${d%/v2-dialogue-trial-r5}
  suffix=${prefix#/dev/shm/jacob-frontend.}
  case "$suffix" in ''|*[!A-Za-z0-9]*) exit 2;; esac
  case "$pid:$token:$budget" in *[!0-9:]*|'') exit 2;; esac
  [ "$budget" -ge 1 ] && [ "$budget" -le 2700 ] || exit 2
  [ -d "$d" ] && [ ! -L "$d" ] && same "$pid" "$token" || exit 2
  # Only the test fixture may override paths. No test env is set on Mini 2.
  if [ "${R5_FIXTURE:-}" = "fixture" ]; then
    case "${R5_FIXTURE_DIR:-}" in /tmp/r5-fixture-*) ;; *) exit 2;; esac
    q="$R5_FIXTURE_DIR/q"
    root="$R5_FIXTURE_DIR/stock"
  else
    q=/system/vendor/quasar/q
    root=/system/vendor/quasar
  fi
  : > "$d/guardian-armed"
  n=0
  reason=
  while [ "$n" -lt "$budget" ]; do
    [ -f "$d/guardian-finished" ] && exit 0
    if ! same "$pid" "$token"; then reason=CONTROLLER_LOST; break; fi
    sleep 1
    n=$((n+1))
  done
  [ -n "$reason" ] || reason=DEADLINE
  [ -f "$d/stock-stop-attempted" ] || exit 0

  cleanup=not_required
  if [ -f "$d/launcher.owner" ]; then
    if stop_owned_launcher; then cleanup=owned_launcher_stopped
    else cleanup=owned_launcher_stop_failed; fi
  fi
  if stock_up; then
    printf 'NO_RESTORE_REQUIRED reason=%s cleanup=%s\n' "$reason" "$cleanup" > "$d/guardian-result" || :
    exit 0
  fi
  # If controller is still alive at deadline, it owns restoration. Do not race.
  if [ "$reason" != CONTROLLER_LOST ]; then
    request
    printf 'RECOVERY_DEFERRED_TO_LIVE_CONTROLLER reason=%s\n' "$reason" > "$d/guardian-result" || :
    exit 0
  fi
  if [ "$cleanup" = owned_launcher_stop_failed ]; then
    request
    printf 'RECOVERY_FAILED=owned_launcher_not_stopped\n' > "$d/guardian-result" || :
    exit 1
  fi
  # Only restore after verifying the known stock config and q start contract.
  if ! stock_config || [ ! -x "$q" ] || ! sh -n "$q" ||
     ! grep -Eq '^[[:space:]]*start\)' "$q"; then
    request
    printf 'RECOVERY_FAILED=stock_preflight\n' > "$d/guardian-result" || :
    exit 1
  fi
  # Two detached guardians cannot both be recovery owners.
  if ! mkdir "$d/guardian-restore-lock" 2>/dev/null; then
    printf 'RECOVERY_SKIPPED=other_recovery_owner\n' > "$d/guardian-result" || :
    exit 1
  fi
  # One guarded q start. Unavailable recovery diagnostics NEVER prevent
  # restarting stock Alice after the verified controller has disappeared.
  if ! stock_up; then
    if [ ! -L "$d/guardian-qstart.log" ] && ( : > "$d/guardian-qstart.log" ) 2>/dev/null; then
      qstart_log="$d/guardian-qstart.log"
    else
      qstart_log=/dev/null
      printf '%s\n' 'GUARDIAN_DIAGNOSTIC=unavailable reason=qstart_log_unwritable' > "$d/guardian-result" || :
    fi
    "$q" start >"$qstart_log" 2>&1 &
  fi
  n=0
  stable=0
  while [ "$n" -lt 50 ]; do
    if stock_up && stock_config; then
      stable=$((stable+1))
      if [ "$stable" -ge 3 ]; then
        printf 'GUARDIAN_STOCK_RESTORED=confirmed reason=%s cleanup=%s\n' "$reason" "$cleanup" > "$d/guardian-result" || :
        exit 0
      fi
    else
      stable=0
    fi
    sleep 1
    n=$((n+1))
  done
  request
  printf 'RECOVERY_FAILED=stock_not_verified reason=%s\n' "$reason" > "$d/guardian-result" || :
  exit 1
  ;;
 *) exit 2;;
esac
