#!/bin/sh
set -eu
umask 077
# ssh starts this script in the freshly verified kit. No boot or install modes.
. ./common.sh
setup_paths "$2" "$3"
[ "$(pwd -P)" = "$v" ] || fail stage
plain "$base/release" && [ "$(cat "$base/release")" = "$release" ] || fail release
case "$1" in
 trial)
  [ ! -e "$d/started" ] && [ ! -e "$d/exit" ] && [ ! -e "$d/stop" ] || fail used
  mkdir "$d/starting" || fail used
  trap 'rm -f "$d/client.json"; discard_payload' EXIT
  [ ! -e /data/opt/jacob-natural/enabled ] && [ ! -L /data/opt/jacob-natural/enabled ] &&
  [ ! -e "$supervisor" ] && [ ! -L "$supervisor" ] || fail service_active
  [ ! -e "$lock" ] && [ ! -L "$lock" ] || fail capture_busy
  verified || fail digest
  stock_up && stock_config && q_ok || fail stock_not_ready
  unmuted || fail muted
  memory 16000 || fail memory
  set -C
  cat > "$d/client.json"
  set +C
  plain "$d/client.json" && [ -s "$d/client.json" ] && [ "$(wc -c < "$d/client.json")" -le 8192 ] || fail credentials
  chmod 600 "$d/client.json"
  log_target
  # The controller owns the secret and its own trap from this point on.
  nohup setsid sh "$v/controller.sh" "$release" "$run" trial </dev/null >"$log" 2>&1 &
  trap - EXIT
  n=0
  while [ ! -f "$d/started" ] && [ ! -f "$d/exit" ] && [ "$n" -lt 10 ]; do sleep 1; n=$((n+1)); done
  if [ ! -f "$d/started" ] && [ ! -f "$d/exit" ]; then
   : > "$d/stop"
   rm -f "$d/client.json"
   discard_payload
   fail controller_not_started
  fi
  echo "STARTED=$run"
  ;;
 poll|stop)
  if [ "$1" = stop ] && [ ! -f "$d/exit" ]; then
   : > "$d/stop"
   if [ ! -d "$d/starting" ]; then discard_payload; fi
  fi
  # Only present a terminal receipt after the controller or its guardian has
  # released its own lock. Never read a previous session or take another lock.
  if [ -f "$d/exit" ] || { [ -f "$d/guardian-result" ] && ! owned_lock; }; then
   if [ -f "$d/exit" ] && [ "$(cat "$d/exit")" = 0 ] && plain "$d/result.sha256" &&
    plain "$d/outcome.json" && plain "$d/restore" && [ "$(cat "$d/restore")" = confirmed ] &&
    [ "$(cat "$d/go-exit")" = 0 ] && valid_outcome "$d/outcome.json" "$run" "$release" &&
    [ "$(sha "$d/outcome.json")" = "$(cat "$d/result.sha256")" ] && ! owned_lock; then
    echo SAVED
    cat "$d/outcome.json"
    cat "$d/result.sha256"
    echo STOCK_RESTORE=confirmed
   else
    echo ENDED
    if ! owned_lock && stock_up && stock_config; then echo STOCK_RESTORE=confirmed; else echo STOCK_RESTORE=unconfirmed; fi
    if plain "$d/control.log"; then
     grep -E '^JACOB_(ERROR|MEMORY_KIB)=[a-zA-Z0-9_]+$' "$d/control.log" || :
    fi
   fi
  elif [ ! -f "$d/started" ]; then
   echo STAGED
  else
   echo "$4" > "$d/phone"
   echo ACTIVE
  fi
  for f in prompt button voice cue actions diagnostic state; do
   if plain "$d/$f"; then cat "$d/$f"; fi
  done
  ;;
 *) fail unsupported;;
esac
