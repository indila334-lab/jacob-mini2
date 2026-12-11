#!/bin/sh
# R5 isolated lifecycle watcher. Non-invasive: signals lost-controller recovery, never changes services.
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
# Clean ONLY the R5 launcher whose PID/start ticks were recorded by its owner.
# This never signals a stock Alice process or an unverified PID.
stop_owned_launcher() {
  [ -f "$d/launcher.owner" ] && [ ! -L "$d/launcher.owner" ] || return 0
  read -r target target_start < "$d/launcher.owner" || return 1
  case "$target:$target_start" in *[!0-9:]*|'') return 1;; esac
  [ -n "$target" ] && [ -n "$target_start" ] || return 1
  if same "$target" "$target_start"; then
    kill -TERM "$target" 2>/dev/null || return 1
    k=0
    while same "$target" "$target_start" && [ "$k" -lt 6 ]; do
      sleep 1
      k=$((k+1))
    done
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
  case "$d" in
   /dev/shm/jacob-frontend.*/v2-dialogue-trial-r5) ;; 
   *) exit 2;;
  esac
  case "$pid:$token:$budget" in *[!0-9:]*|'') exit 2;; esac
  [ "$budget" -ge 1 ] && [ "$budget" -le 2700 ] || exit 2
  [ -d "$d" ] && [ ! -L "$d" ] && same "$pid" "$token" || exit 2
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
  # An owner-initiated stop that never happened needs no recovery.
  [ -f "$d/stock-stop-attempted" ] || exit 0
  cleanup=not_required
  if [ -f "$d/launcher.owner" ]; then
    if stop_owned_launcher; then cleanup=owned_launcher_stopped
    else cleanup=owned_launcher_stop_failed; fi
  fi
  # If stock is already back, never request a competing restoration.
  if pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; then
    printf 'NO_RESTORE_REQUIRED reason=%s cleanup=%s\n' "$reason" "$cleanup" > "$d/guardian-result"
    exit 0
  fi
  # This is not a service restarter. Report an unmet recovery need.
  if mkdir "$d/guardian-request-lock" 2>/dev/null; then
    printf 'RECOVERY_REQUESTED=%s cleanup=%s\n' "$reason" "$cleanup" > "$d/guardian-request-lock/reason"
  fi
  ;;
 *) exit 2;;
esac
