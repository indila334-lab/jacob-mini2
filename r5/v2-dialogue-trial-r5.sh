#!/bin/sh
# R5 ISOLATED: owner-initiated experimental multi-turn XiaoZhi. No firmware or persistent install.
# From pinned historic controller skeleton, NOT assumed to be exact current R4diag.
set -eu
umask 077
stage=${2:-}
case "$stage" in /dev/shm/jacob-frontend.*) ;; *) exit 2 ;; esac
suffix=${stage#/dev/shm/jacob-frontend.}
case "$suffix" in ''|*[!A-Za-z0-9]*) exit 2 ;; esac
[ -d "$stage" ] && [ ! -L "$stage" ]
d="$stage/v2-dialogue-trial-r5"
q=/system/vendor/quasar/q
bin_dir="$stage/v2-binaries-r5"
connector="$bin_dir/jacob-auto-connector-arm"
gpio=/sys/class/gpio/gpio414/value
root=/system/vendor/quasar
say() { echo "$*"; }
die() { say "JACOB_CONVERSATION_ERROR=$1"; exit 1; }
identity() {
 case "${1:-}" in ''|*[!0-9]*) return 1 ;; esac
 [ "$1" -gt 1 ] || return 1
 line=$(cat "/proc/$1/stat" 2>/dev/null) || return 1
 rest=${line##*) }
 set -- $rest
 [ "$#" -ge 20 ] && [ "$1" != Z ] && [ "$1" != X ] || return 1
 shift 19
 printf '%s\n' "$1"
}
same() { [ -n "$2" ] && [ "$(identity "$1" 2>/dev/null || true)" = "$2" ]; }
# Bound the R5 smoke, don't confuse SOFT time budgets with provider blocks.
turns=${JACOB_R5_TURNS:-3}
case "$turns" in ''|*[!0-9]*) echo "JACOB_R5_SOFT_TURNS_INVALID actual=$turns expected=1..16";exit 2;; esac
[ "$turns" -ge 1 ] && [ "$turns" -le 16 ] || { echo "JACOB_R5_SOFT_TURNS_INVALID actual=$turns expected=1..16";exit 2; }
# Per turn Go max=125 s, shell adds 30, R5 watcher adds 120.
go_budget=$((125 * turns + 50))
controller_budget=$((go_budget + 30))
guardian_budget=$((go_budget + 120))
private_config() {
 [ -f "$d/client.json" ] && [ ! -L "$d/client.json" ] || return 1
 # Some Mini 2 firmware images omit stat. Check POSIX ls mode field instead.
 # The Go client independently validates regular file and permission bits.
 LC_ALL=C ls -ld "$d/client.json" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'
}
muted() { [ "$(cat "$gpio" 2>/dev/null || true)" != 1 ]; }
stock_up() { pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock_down() { ! pidof maind >/dev/null 2>&1 && ! pidof quasar_launcher2 >/dev/null 2>&1 && ! pidof begemot >/dev/null 2>&1; }
stock_config() {
 [ -f "$root/.leon-voice-stock.cfg" ] && [ -f "$root/.leon-voice-stock.sha256" ] &&
 [ "$(cat "$root/.leon-voice-stock.sha256")" = "$(sha256sum "$root/.leon-voice-stock.cfg" | cut -d ' ' -f 1)" ] &&
 cmp -s "$root/quasar.cfg" "$root/.leon-voice-stock.cfg" &&
 [ ! -e "$root/.leon-voice-trial.pending" ] && [ ! -L "$root/.leon-voice-trial.pending" ]
}
# V2 trials are isolated: no changes to the earlier controller.
verify_binary() {
 name=$1; digest=$2
 p="$bin_dir/$name"
 [ -f "$p" ] && [ ! -L "$p" ] && [ -x "$p" ] &&
 [ "$(sha256sum "$p" | cut -d ' ' -f 1)" = "$digest" ]
}
# SOFT OBSERVABILITY ONLY: never use a text log to veto a completed Go turn.
# Go exit and guardian stock recovery are independent authoritative outcomes.
# Always returns 0, including broken grep/sed, missing log and output errors.
report_completed_turns() {
 report_log=$1
 report_limit=$2
 if [ -z "$report_log" ] || [ ! -r "$report_log" ]; then
  printf '%s\n' "JACOB_R5_DIAGNOSTIC=unavailable reason=controller_log_unreadable" "JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed" || :
  return 0
 fi
 report_count=$(sed -n 's/^JACOB_DIALOGUE_TURNS_COMPLETED=\([0-9][0-9]*\)$/\1/p' "$report_log" 2>/dev/null | tail -n 1) || report_count=
 case "$report_count" in
  ''|*[!0-9]*)
   printf '%s\n' "JACOB_R5_DIAGNOSTIC=unavailable reason=completion_marker_missing_or_parser_failed" "JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed" || :
   return 0
   ;;
 esac
 case "$report_limit" in
  ''|*[!0-9]*)
   printf '%s\n' "JACOB_R5_DIAGNOSTIC=unavailable reason=expected_turn_count_invalid" "JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed" || :
   return 0
   ;;
 esac
 if [ "$report_count" -lt 1 ] || [ "$report_count" -gt "$report_limit" ]; then
  printf '%s\n' "JACOB_R5_DIAGNOSTIC=inconsistent actual=$report_count expected=1..$report_limit" "JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed" || :
 elif [ "$report_count" -lt 3 ]; then
  printf '%s\n' "JACOB_R5_DIAGNOSTIC=observed actual=$report_count" "JACOB_R5_THREE_TURN_ACCEPTANCE=not_reached actual=$report_count expected_min=3" || :
 else
  printf '%s\n' "JACOB_R5_DIAGNOSTIC=observed actual=$report_count" "JACOB_R5_THREE_TURN_ACCEPTANCE=pass" || :
 fi
 return 0
}

preflight() {
 # Check live R4diag receipt when present but do not use old R2/R3 selftests
 # as a gate. The R4diag physical two-turn success is separately documented.
 [ -f "$stage/v2-guardian-signal-r5.sh" ] && [ ! -L "$stage/v2-guardian-signal-r5.sh" ] && sh -n "$stage/v2-guardian-signal-r5.sh" || die R5_HARD_GUARDIAN_MISSING
 [ -f "$stage/v2-dialogue-trial-r4diag/restored" ] || say "JACOB_R5_PRIOR_R4_RESTORED_RECEIPT=not_found_warning"
 [ -x "$q" ] && sh -n "$q" && grep -Eq '^[[:space:]]*stop\)' "$q" && grep -Eq '^[[:space:]]*start\)' "$q" || die q_contract
 verify_binary jacob_stream_capture b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c || die rust_digest
 verify_binary jacob-auto-connector-arm 8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716 || die go_digest
 verify_binary jacob_followup_capture 76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6 || die followup_digest
 # The owner physically proved R4diag's player; its actual SHA was NOT
 # published with that receipt. Compare the R5 copy to the existing R4diag
 # binary at runtime rather than invent a fixed digest for the wrong version.
 player_reference="$stage/v2-binaries-r4diag/pcm-output-armhf"
 [ -f "$player_reference" ] && [ ! -L "$player_reference" ] && [ -x "$player_reference" ] || die R5_HARD_PROVEN_PLAYER_REFERENCE_MISSING
 player_sha=$(sha256sum "$player_reference" | cut -d ' ' -f 1)
 verify_binary pcm-output-armhf "$player_sha" || die R5_HARD_PLAYER_DIFFERS_FROM_R4DIAG
 [ -r /etc/ssl/certs/ca-certificates.crt ] || die ca_missing
 stock_config && stock_up || die stock_not_ready
 ! muted || die mic_muted_or_unknown
 [ ! -e /dev/shm/jacob-independent-capture.lock ] || die capture_lock_exists
# Allow a bounded pre-stop margin while stock Alice still owns most RAM.
 # Physical read-only check 2026-12-10: MemAvailable=18568 kB before stock shutdown.
 # The strict >=30000 kB post-stop and >=12000 kB in-turn checks remain.
 awk '/^MemAvailable:/ {ok=($2>=16000)} END {exit !ok}' /proc/meminfo || die low_memory_before_stop
 df -k /dev/shm | awk 'NR==2 {ok=($4>=12000)} END {exit !ok}' || die low_tmpfs
}
# Bounded child handling; only signal a process with verified PID/start ticks.
child= token=
start_child() {
 "$@" &
 child=$!
 token=$(identity "$child" 2>/dev/null || true)
}
child_live() { [ -n "$child" ] && same "$child" "$token"; }
stop_child() {
 if child_live; then
  kill -TERM "$child" 2>/dev/null || true
  sleep 4
  if child_live; then kill -KILL "$child" 2>/dev/null || true; sleep 1; fi
 fi
 ! child_live || return 1
 if [ -n "$child" ]; then wait "$child" 2>/dev/null || true; fi
 child= token=
}
await_child() {
 max=$1
 n=0
 while child_live && [ "$n" -lt "$max" ]; do sleep 1; n=$((n+1)); done
 if child_live; then stop_child; return 124; fi
 rc=0
 wait "$child" || rc=$?
 child= token=
 return "$rc"
}

# Independent V2 detached owner of trial and recovery.
restore() {
 final_rc=$?
 trap - EXIT INT TERM
 set +e
 stop_child
 child_rc=$?
 rm -f "$d/client.json"
 if [ "$child_rc" -ne 0 ]; then
  say JACOB_V2_RESTORE=launcher_child_stop_failed
  final_rc=1
 fi
 if [ -f "$d/stock-stop-attempted" ]; then
  if ! pidof quasar_launcher2 >/dev/null 2>&1; then
   say JACOB_V2_RESTORE=starting_stock
   start_child "$q" start
   n=0
   while child_live && ! stock_up && [ "$n" -lt 25 ]; do sleep 1; n=$((n+1)); done
   if child_live; then
    say JACOB_V2_Q_START=still_running
    child= token=
   else
    start_rc=0
    await_child 1 || start_rc=$?
    say "JACOB_V2_Q_START_EXIT=$start_rc"
   fi
  fi
  n=0
  while ! stock_up && [ "$n" -lt 35 ]; do sleep 1; n=$((n+1)); done
 fi
 if stock_up && stock_config; then
  say JACOB_V2_RESTORE=stock_processes_and_config_verified
  : > "$d/restored"
  : > "$d/guardian-finished"
  [ ! -d /dev/shm/jacob-independent-capture.lock ] || rmdir /dev/shm/jacob-independent-capture.lock
 else
  say JACOB_V2_RESTORE=FAILED
  final_rc=1
 fi
 echo "$final_rc" > "$d/exit"
 exit "$final_rc"
}
case "$1" in
 launch)
  [ "${JACOB_R5_OPTIN:-}" = yes_r5_multiturn ] || die R5_HARD_EXPLICIT_OPTIN_REQUIRED
  preflight
  mkdir "$d" || die already_attempted
  if ! cat > "$d/client.json"; then rm -f "$d/client.json"; die config_transfer; fi
  if [ ! -s "$d/client.json" ] || [ "$(wc -c < "$d/client.json")" -gt 8192 ]; then
   rm -f "$d/client.json"; die config_size
  fi
  chmod 600 "$d/client.json" || { rm -f "$d/client.json"; die chmod_failed; }
  private_config || { rm -f "$d/client.json"; die config_permissions; }
  # Log is OBSERVE only. An unavailable or even directory-typed
  # controller.log must never veto the actual detached process spawn.
  if [ ! -L "$d/controller.log" ] && ( : > "$d/controller.log" ) 2>/dev/null; then
   controller_log_target="$d/controller.log"
  else
   controller_log_target=/dev/null
   say "JACOB_R5_DIAGNOSTIC=unavailable reason=controller_log_unwritable"
  fi
  JACOB_V2_INTERNAL=yes JACOB_R5_TURNS="$turns" nohup setsid sh "$stage/v2-dialogue-trial-r5.sh" detached "$stage" </dev/null >"$controller_log_target" 2>&1 &
  n=0
  while [ ! -f "$d/armed" ] && [ ! -f "$d/exit" ] && [ "$n" -lt 10 ]; do sleep 1; n=$((n+1)); done
  if [ ! -f "$d/armed" ]; then
   if [ -f "$d/controller.log" ] && [ -r "$d/controller.log" ]; then
    cat "$d/controller.log" 2>/dev/null || :
   fi
   if [ -f "$d/exit" ]; then
    die "R5_CONTROLLER_EXITED_BEFORE_ARMED actual=exit_receipt expected=armed"
   fi
   die "R5_CONTROLLER_NOT_ARMED actual=missing expected=armed"
  fi
  say JACOB_V2_CONTROLLER=detached
  ;;
 detached)
  [ "$JACOB_V2_INTERNAL" = yes ] || die internal_only
  trap 'rm -f "$d/client.json"; echo 1 > "$d/exit"' EXIT
  preflight
  private_config || die config_permissions
  mkdir /dev/shm/jacob-independent-capture.lock || die lock_busy
  trap restore EXIT
  trap 'exit 143' INT TERM
  # Dedicated watcher sees the real detached V2 controller PID/start ticks.
  # Signal-only mode: this is NOT YET autonomous stock recovery.
  owner_start=$(identity "$$") || die guard_controller_identity
  # Guardian startup is operational; guardian.log is advisory, never a gate.
  if [ ! -L "$d/guardian.log" ] && ( : > "$d/guardian.log" ) 2>/dev/null; then
   guardian_log_target="$d/guardian.log"
  else
   guardian_log_target=/dev/null
   say "JACOB_R5_DIAGNOSTIC=unavailable reason=guardian_log_unwritable"
  fi
  nohup setsid sh "$stage/v2-guardian-signal-r5.sh" watch "$d" "$$" "$owner_start" "$guardian_budget" </dev/null >"$guardian_log_target" 2>&1 &
  armed=0
  n=0
  while [ ! -f "$d/guardian-armed" ] && [ "$n" -lt 6 ]; do sleep 1; n=$((n+1)); done
  [ -f "$d/guardian-armed" ] || die guardian_not_armed
  : > "$d/armed"
  : > "$d/stock-stop-attempted"
  start_child "$q" stop
  stop_rc=0
  await_child 20 || stop_rc=$?
  say "JACOB_V2_Q_STOP_EXIT=$stop_rc"
  [ "$stop_rc" != 124 ] || die q_stop_timeout
  n=0
  while ! stock_down && [ "$n" -lt 8 ]; do sleep 1; n=$((n+1)); done
  stock_down || die stock_still_running
  say JACOB_V2_STOCK_STOPPED=yes
  ! muted || die mic_muted_or_unknown_after_stop
  awk '/^MemAvailable:/ {ok=($2>=30000)} END {exit !ok}' /proc/meminfo || die low_memory_after_stop
  [ "$(cat /proc/asound/card0/pcm0p/sub0/status 2>/dev/null)" = closed ] || die playback_not_idle
  say JACOB_V2_TURN_BEGIN
  start_child env LEON_XIAOZHI_CONFIG="$d/client.json" JACOB_DIALOGUE_OPTIN=yes_r5_multiturn JACOB_R5_MAX_TURNS="$turns" SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt GOMAXPROCS=1 GOMEMLIMIT=24MiB "$connector" --auto-device-dialogue "$bin_dir"
  [ -n "$token" ] || die launcher_identity
  # Permit the independent guardian to stop ONLY this launcher if controller dies.
  printf '%s %s\n' "$child" "$token" > "$d/launcher.owner" || die launcher_owner_record_failed
  elapsed=0
  while child_live; do
   ! muted || die mic_muted_during_turn
   stock_down || die stock_restarted_during_turn
   awk '/^MemAvailable:/ {ok=($2>=12000)} END {exit !ok}' /proc/meminfo || die low_memory_during_turn
   [ "$elapsed" -lt "$controller_budget" ] || die "R5_SOFT_CONVERSATION_DEADLINE_actual_${elapsed}_expected_${controller_budget}"
   sleep 1
   elapsed=$((elapsed+1))
  done
  turn_rc=0
  await_child 1 || turn_rc=$?
  say "JACOB_V2_LAUNCHER_EXIT=$turn_rc"
  # Go and stock restoration determine hardware outcome. Numeric Go failure
  # must remain fatal; observation of a line in a logfile never is.
  [ "$turn_rc" -eq 0 ] || die "R5_GO_EXIT_NONZERO_actual_$turn_rc"
  say "JACOB_R5_GO_RESULT=exit_zero"
  report_completed_turns "$d/controller.log" "$turns" || :
  ! muted || die mic_muted_after_turn
  say JACOB_V2_AUDIO_PATH=success
  ;;
 status)
  [ -d "$d" ] || die not_launched
  if [ -r "$d/controller.log" ]; then
   cat "$d/controller.log" || say "JACOB_R5_DIAGNOSTIC=unavailable reason=status_log_read_failed"
  else
   say "JACOB_R5_DIAGNOSTIC=unavailable reason=status_log_unreadable"
  fi
  if [ -f "$d/exit" ]; then
   if [ -f "$d/restored" ]; then say JACOB_V2_RESTORE=confirmed
   else say JACOB_V2_RESTORE=NOT_CONFIRMED; exit 1; fi
   [ "$(cat "$d/exit")" = 0 ] || exit 1
   say JACOB_V2_TRIAL_COMPLETE
  else say JACOB_V2_TRIAL=running; exit 2; fi
  ;;
 *) exit 2 ;;
esac
