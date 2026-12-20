#!/bin/sh
# Shared input only. Alice and the home controller retain all hardware ownership.
set -eu
umask 077
export LC_ALL=C
release=$2
run=$3
case "$release$run" in *[!0-9a-f]*) exit 25;; esac
[ "${#release}" = 64 ] && [ "${#run}" = 24 ] || exit 25
base=/dev/shm/jacob-ram.$run
v=$base/kit
d=$base/work
lock=/dev/shm/jacob-independent-capture.lock
plain() { [ -f "$1" ] && [ ! -L "$1" ]; }
stock() { pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
unmuted() { [ "$(cat /sys/class/gpio/gpio414/value 2>/dev/null || :)" = 1 ]; }
owner() { plain "$lock/owner" && [ "$(cat "$lock/owner")" = "$run" ]; }
# Only signal the child we launched, even if a PID has been recycled.
identity() {
 IFS= read -r line < "/proc/$1/stat" || return 1
 rest=${line##*) }
 set -- $rest
 [ "$#" -ge 20 ] && [ "$1" != Z ] || return 1
 shift 19
 echo "$1"
}
alive() { [ -n "$born" ] && [ "$(identity "$agent" 2>/dev/null || :)" = "$born" ]; }
verified() {
 plain SHA256SUMS && [ "$(sha256sum SHA256SUMS | cut -d ' ' -f1)" = "$release" ] || return 1
 while read -r hash file; do
  plain "$file" && [ "$(sha256sum "$file" | cut -d ' ' -f1)" = "$hash" ] || return 1
 done < SHA256SUMS
}
[ "$(pwd -P)" = "$v" ] && plain "$base/release" && [ "$(cat "$base/release")" = "$release" ] || exit 25
case "$1" in
 trial)
  mkdir "$d/starting"
  fail_start() {
   rm -f "$d/client.json" "$v/agent" "$v/pcm-output-armhf"
   if owner; then rm -f "$lock/owner"; rmdir "$lock"; fi
   echo START_FAILED > "$d/end"
  }
  trap fail_start EXIT
  stock || { echo JACOB_ERROR=stock_not_ready >&2; exit 1; }
  unmuted || { echo JACOB_ERROR=muted >&2; exit 1; }
  verified || exit 22
  [ -r /etc/ssl/certs/ca-certificates.crt ] || exit 20
  [ ! -f "$d/stop" ] || exit 25
  set -C
  cat > "$d/client.json"
  set +C
  plain "$d/client.json" && [ -s "$d/client.json" ] && [ "$(wc -c < "$d/client.json")" -le 8192 ] || exit 22
  chmod 600 "$d/client.json"
  mkdir "$lock" || { echo JACOB_ERROR=capture_busy >&2; exit 1; }
  echo "$run" > "$lock/owner" || { rmdir "$lock" || :; exit 1; }
  nohup setsid sh "$v/house.sh" run "$release" "$run" </dev/null >/dev/null 2>&1 &
  trap - EXIT
  echo "STARTED=$run"
  ;;
 run)
  owner || exit 25
  finish() {
   trap - EXIT
   set +e
   rm -f "$d/client.json" "$d/pcm-output-armhf" "$v/agent" "$v/pcm-output-armhf"
   if owner; then rm -f "$lock/owner"; rmdir "$lock"; fi
   echo "$reason" > "$d/end.tmp" && mv "$d/end.tmp" "$d/end"
  }
  reason=START_FAILED
  trap finish EXIT
  trap ': > "$d/stop"' TERM INT
  stock && unmuted && verified && [ ! -f "$d/stop" ] || exit 1
  ln -s "$v/pcm-output-armhf" "$d/pcm-output-armhf"
  JACOB_OWNER=mini2-house SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt GOMAXPROCS=1 GOMEMLIMIT=24MiB \
    "$v/agent" home-lights "$d" "$run" "$release" </dev/null >/dev/null 2>&1 &
  agent=$!
  born=$(identity "$agent" 2>/dev/null || :)
  last=; quiet=0; stopping=0; reason=DONE
  while alive; do
   if ! stock; then reason=STOCK_LOST; : > "$d/stop"; fi
   if ! unmuted; then reason=MUTED; : > "$d/stop"; fi
   now=$(cat "$d/pulse" 2>/dev/null || :)
   if [ "$now" = "$last" ]; then quiet=$((quiet+1)); else quiet=0; last=$now; fi
   if [ "$quiet" -gt 65 ]; then reason=STALLED; : > "$d/stop"; fi
   if [ -f "$d/stop" ]; then
    stopping=$((stopping+1))
    if [ "$stopping" -ge 5 ] && alive; then kill -TERM "$agent" 2>/dev/null || :; fi
    if [ "$stopping" -ge 10 ] && alive; then kill -KILL "$agent" 2>/dev/null || :; fi
   fi
   sleep 1
  done
  if ! wait "$agent"; then if [ "$reason" = DONE ]; then reason=AGENT_EXIT; fi; fi
  ;;
 poll|wake|stop)
  if [ "$1" = stop ] && ! plain "$d/end"; then : > "$d/stop"; fi
  if [ "$1" = wake ] && owner && plain "$d/status.json" && grep -q '"State":"ARMED"' "$d/status.json"; then
   : > "$d/wake"
  fi
  if plain "$d/end"; then cat "$d/end"; elif [ -d "$d/starting" ]; then echo ACTIVE; else echo START_FAILED; fi
  if stock; then echo ALICE_UP; else echo ALICE_DOWN; fi
  if plain "$d/status.json"; then cat "$d/status.json"; fi
  ;;
 *) exit 25;;
esac
