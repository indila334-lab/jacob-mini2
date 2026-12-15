#!/bin/sh
set -eu
umask 077
cd "${0%/*}"
. ./common.sh
setup_paths "$1" "$2"
mode=$3
case "$mode" in trial|serve) ;; *) fail mode;; esac
[ -d "$d" ] && [ ! -L "$d" ] || fail stage
# No link to a previous run's armed, log or restored files.
[ ! -f "$d/owner" ] || fail already_running
trap 'rc=$?; rm -f "$d/client.json"; echo "$rc" > "$d/exit"' EXIT
echo "$$ $(ident "$$")" > "$d/started"
verified || fail digest
plain "$d/client.json" && [ -s "$d/client.json" ] && [ "$(wc -c < "$d/client.json")" -le 8192 ] || fail config
chmod 600 "$d/client.json"
[ -r /etc/ssl/certs/ca-certificates.crt ] || fail ca
stock_up && stock_config && q_ok || fail stock_not_ready
unmuted || fail muted
memory 16000 || fail memory
[ ! -f "$d/stop" ] || fail stopped
mkdir "$lock" || fail capture_busy
echo "$run" > "$lock/owner" || { rmdir "$lock"; fail lock_owner; }
finish() {
 rc=$?
 trap - EXIT INT TERM
 set +e
 if restore_stock; then
  echo confirmed > "$d/restore"
  if [ "$rc" = 0 ] && [ "$mode" = trial ] && [ -f "$d/outcome.json" ]; then
   sh "$v/archive.sh" "$release" "$run" trial || rc=9
  fi
  : > "$d/finished"
  unlock || rc=10
 else
  echo failed > "$d/restore"
  rc=11
 fi
 echo "$rc" > "$d/exit.tmp" && mv "$d/exit.tmp" "$d/exit"
 exit "$rc"
}
trap finish EXIT
trap 'exit 143' TERM INT
echo "$$ $(ident "$$")" > "$d/owner"
nohup setsid sh "$v/guardian.sh" "$release" "$run" </dev/null >/dev/null 2>&1 &
n=0
while [ ! -f "$d/guard" ] && [ "$n" -lt 6 ]; do sleep 1; n=$((n+1)); done
owner_alive "$d/guard" || fail guardian_missing
[ ! -f "$d/stop" ] || fail stopped
unmuted && stock_up && stock_config || fail changed
: > "$d/stopping"
"$q" stop </dev/null >/dev/null 2>&1 &
stopid=$!
if stamp=$(ident "$stopid"); then echo "$stopid $stamp" > "$d/qstop.owner"; fi
n=0
while owner_alive "$d/qstop.owner" && [ "$n" -lt 20 ]; do sleep 1; n=$((n+1)); done
if owner_alive "$d/qstop.owner"; then fail stop_timeout; fi
wait "$stopid" || :
n=0
while ! stock_down && [ "$n" -lt 8 ]; do sleep 1; n=$((n+1)); done
stock_down || fail stock_busy
[ "$(cat /proc/asound/card0/pcm0p/sub0/status)" = closed ] || fail alsa_busy
memory 30000 || fail low_after_stop
if grep -q '  expand[.]sh$' "$v/SHA256SUMS"; then
 sh "$v/expand.sh" --expand "$d" || fail expand
else
 gzip -dc "$v/agent.gz" > "$d/agent" || fail expand
 ln -s "$v/capture" "$d/capture"
fi
[ "$(sha "$d/agent")" = "$(cat "$v/agent.sha256")" ] || fail agent_digest
chmod 700 "$d/agent"
ln -s "$v/pcm-output-armhf" "$d/pcm-output-armhf"
unmuted && owner_alive "$d/guard" || fail not_ready
[ ! -f "$d/stop" ] || fail stopped
JACOB_OWNER=mini2-natural SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt GOMAXPROCS=1 GOMEMLIMIT=24MiB \
 "$d/agent" "$mode" "$d" "$run" "$release" </dev/null >/dev/null 2>&1 &
agent=$!
born=$(ident "$agent") || fail agent_start
echo "$agent $born" > "$d/agent.owner"
pulse=; quiet=0; seq=0
while same "$agent" "$born"; do
 [ ! -f "$d/stop" ] || exit 143
 unmuted || fail muted
 stock_down || fail stock_restarted
 owner_alive "$d/guard" || fail guardian_lost
 memory 12000 || fail low_during_turn
 now=$(cat "$d/pulse" 2>/dev/null || :)
 if [ "$now" = "$pulse" ]; then quiet=$((quiet+1)); else pulse=$now; quiet=0; fi
 [ "$quiet" -le 65 ] || fail progress_stalled
 seq=$((seq+1))
 echo "$seq" > "$d/watch"
 if [ "$mode" = serve ] && [ -f "$d/outcome.json" ] && [ ! -f "$d/archived" ]; then
  sh "$v/archive.sh" "$release" "$run" serve || fail archive
 fi
 sleep 1
done
rc=0
wait "$agent" || rc=$?
echo "$rc" > "$d/go-exit"
[ "$mode" = trial ] && [ "$rc" = 0 ] && [ -s "$d/outcome.json" ] || fail agent_exit
exit 0
