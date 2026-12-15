#!/bin/sh
# Shared by the owner and its independent stock recovery process.
export LC_ALL=C
base=/data/opt/jacob-natural
root=/system/vendor/quasar
q=$root/q
gpio=/sys/class/gpio/gpio414/value
lock=/dev/shm/jacob-independent-capture.lock
boot=/etc/init.d/S99zzjacob
supervisor=/dev/shm/jacob-natural.supervisor
log_target() {
 log=/dev/null
 if [ ! -L "$d/control.log" ] && ( : > "$d/control.log" ) 2>/dev/null; then
  log="$d/control.log"
 fi
}
fail() { echo "JACOB_ERROR=$1" >&2; exit 1; }
ident() {
 case "${1:-}" in ''|*[!0-9]*) return 1;; esac
 [ "$1" -gt 1 ] || return 1
 line=$(cat "/proc/$1/stat" 2>/dev/null) || return 1
 rest=${line##*) }
 set -- $rest
 [ "$#" -ge 20 ] && [ "$1" != Z ] && [ "$1" != X ] || return 1
 shift 19
 echo "$1"
}
same() { [ -n "${2:-}" ] && [ "$(ident "$1" || :)" = "$2" ]; }
owner_alive() {
 [ -f "$1" ] && [ ! -L "$1" ] && read -r opid oborn < "$1" && same "$opid" "$oborn"
}
stop_owned() {
 owner_alive "$1" || return 0
 target=$opid; born=$oborn
 kill -TERM "$target" 2>/dev/null || :
 k=0
 while same "$target" "$born" && [ "$k" -lt 7 ]; do sleep 1; k=$((k+1)); done
 if same "$target" "$born"; then kill -KILL "$target" 2>/dev/null || :; sleep 1; fi
 ! same "$target" "$born"
}
sha() { sha256sum "$1" | cut -d ' ' -f1; }
plain() { [ -f "$1" ] && [ ! -L "$1" ]; }
valid_id() {
 case "$1" in ''|*[!0-9a-f]*) return 1;; esac
 [ "${#1}" = "$2" ]
}
setup_paths() {
 valid_id "$1" 64 && valid_id "$2" 24 || fail bad_path
 release=$1
 run=$2
 v=$base/versions/$release
 d=/dev/shm/jacob-natural.$run
}
verified() {
 [ -d "$v" ] && [ ! -L "$v" ] && plain "$v/SHA256SUMS" && [ "$(sha "$v/SHA256SUMS")" = "$release" ] || return 1
 while read -r expected file; do
  plain "$v/$file" && [ "$(sha "$v/$file")" = "$expected" ] || return 1
 done < "$v/SHA256SUMS"
}
stock_config() {
 plain "$root/.leon-voice-stock.cfg" && plain "$root/.leon-voice-stock.sha256" &&
 [ "$(cat "$root/.leon-voice-stock.sha256")" = "$(sha "$root/.leon-voice-stock.cfg")" ] &&
 cmp -s "$root/quasar.cfg" "$root/.leon-voice-stock.cfg" &&
 [ ! -e "$root/.leon-voice-trial.pending" ] && [ ! -L "$root/.leon-voice-trial.pending" ]
}
stock_up() { pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1; }
stock_down() { ! pidof maind >/dev/null 2>&1 && ! pidof quasar_launcher2 >/dev/null 2>&1 && ! pidof begemot >/dev/null 2>&1; }
q_ok() {
 [ -x "$q" ] && sh -n "$q" && grep -Eq '^[[:space:]]*stop\)' "$q" && grep -Eq '^[[:space:]]*start\)' "$q"
}
unmuted() { [ "$(cat "$gpio" 2>/dev/null || :)" = 1 ]; }
memory() {
 avail=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
 case "$avail" in ''|*[!0-9]*) return 1;; esac
 if [ "$avail" -lt "$1" ]; then echo "JACOB_MEMORY_KIB=available_${avail}_required_$1" >&2; return 1; fi
}
owned_lock() { [ -d "$lock" ] && [ ! -L "$lock" ] && [ "$(cat "$lock/owner" 2>/dev/null)" = "$run" ]; }
unlock() { owned_lock && rm -f "$lock/owner" && rmdir "$lock"; }
restore_stock() {
 owned_lock || return 1
 if [ -f "$d/agent.owner" ]; then stop_owned "$d/agent.owner" || return 1; fi
 if [ -f "$d/qstop.owner" ]; then stop_owned "$d/qstop.owner" || return 1; fi
 rm -f "$d/client.json" "$d/agent" "$d/capture"
 stock_config && q_ok || return 1
 if [ -f "$d/stopping" ] && ! stock_up && ! pidof quasar_launcher2 >/dev/null 2>&1; then
  "$q" start </dev/null >/dev/null 2>&1 &
 fi
 count=0; stable=0
 while [ "$count" -lt 45 ]; do
  if stock_up && stock_config; then
   stable=$((stable+1))
   [ "$stable" -lt 2 ] || return 0
  else stable=0; fi
  sleep 1; count=$((count+1))
 done
 return 1
}
valid_outcome() {
 [ "$(awk 'END {print NR}' "$1")" = 1 ] || return 1
 grep -Eq "^\\{\"run\":\"$2\",\"release\":\"$3\",\"turns\":[1-9][0-9]*,\"end\":\"(IDLE|FINISH_COMMAND|CHECK_COMPLETE)\",\"finished_utc\":\"[0-9TZ:-]+\",\"trigger\":\"(NAME|BUTTON)\",\"cue\":\"(CUE_NOTES|CUE_LED|CUE_TERMINAL)?\",\"first_frame\":\"(FIRST_FRAME_MS=[0-9]+)?\",\"probe\":\"(PROBE_MATCH|PROBE_OTHER)?\",\"light_changes\":\"[01]{6}\",\"extra_changes\":[0-9]+,\"volume\":(true|false),\"context_limits\":[0-9]+,\"new_sessions\":[0-9]+,\"other_ends\":[0-9]+,\"after_limit\":[0-9]+,\"check\":\"((MEMORY|NOTE)_(MATCH|MENTION|NO_MATCH|NO_TEXT|NO_SESSION|SAME_SESSION|FIRST_CLOSED|WRONG_SEED|WRONG_QUESTION|CLOSE_UNCONFIRMED|NOT_REQUESTED))?\"\\}$" "$1"
}
