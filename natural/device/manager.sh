#!/bin/sh
set -eu
umask 077
cd "${0%/*}"
. ./common.sh
action=$1
release=$2
valid_id "$release" 64 || fail release
v=$base/versions/$release
case "$action" in rollback|stop) ;; *) verified || fail digest;; esac
# Service-capable builds need separate owner acceptance. This checksum-pinned
# trial has no activation path even when a successful voice receipt exists.
case "$action" in
 start|enable|supervise)
  grep -q '^  "service_activation": "permitted"[,]*$' "$v/params.json" || fail trial_only
  ;;
esac
approved() {
 trial=$1
 valid_id "$trial" 24 || return 1
 snap=$base/saved/$trial
 [ -d "$snap" ] && [ ! -L "$snap" ] && plain "$snap/MANIFEST.sha256" &&
 [ "$(cat "$snap/verification")" = 'mode=trial go=0 stock=confirmed' ] &&
 [ "$(sha "$snap/SHA256SUMS")" = "$release" ] || return 1
 # Reconstruct the complete inventory. An empty/truncated manifest must fail
 # even if individual status markers still exist.
 for f in SHA256SUMS verification outcome.json $(awk '{print $2}' "$v/SHA256SUMS"); do
  plain "$snap/$f" || return 1
 done
 actual=$(cd "$snap" && for f in *; do
   [ "$f" = MANIFEST.sha256 ] || sha256sum "$f" || exit 1
  done) || return 1
 [ "$(printf '%s\n' "$actual" | sha256sum | cut -d ' ' -f1)" = "$(sha "$snap/MANIFEST.sha256")" ] || return 1
 while read -r hash file; do [ "$(sha "$snap/$file")" = "$hash" ] || return 1; done < "$v/SHA256SUMS"
 valid_outcome "$snap/outcome.json" "$trial" "$release"
}
make_stage() {
 [ ! -e "$base/enabled" ] && [ ! -d "$supervisor" ] || fail service_active
 [ ! -e "$lock" ] && [ ! -L "$lock" ] || fail capture_busy
 mkdir "$d"
 trap 'rm -f "$d/client.json"' EXIT
 cat > "$d/client.json"
 plain "$d/client.json" && [ -s "$d/client.json" ] && [ "$(wc -c < "$d/client.json")" -le 8192 ] || fail credentials
 chmod 600 "$d/client.json"
}
launch() {
 echo "$run" > "$base/active.tmp"
 mv "$base/active.tmp" "$base/active"
 log_target
 nohup setsid sh "$v/controller.sh" "$release" "$run" "$1" </dev/null >"$log" 2>&1 &
 trap - EXIT
 n=0
 while [ ! -f "$d/started" ] && [ ! -f "$d/exit" ] && [ "$n" -lt 10 ]; do sleep 1; n=$((n+1)); done
 if [ ! -f "$d/started" ] && [ ! -f "$d/exit" ]; then
  : > "$d/stop"
  rm -f "$d/client.json"
  fail controller_not_started
 fi
 echo "STARTED=$run"
}
request_stop() {
 if plain "$base/active"; then
  active=$(cat "$base/active")
  setup_paths "$release" "$active"
  if [ -d "$d" ] && [ ! -L "$d" ]; then
   : > "$d/stop"
   n=0
   while [ "$n" -lt 65 ] && { owned_lock || owner_alive "$d/started"; }; do sleep 1; n=$((n+1)); done
  fi
 fi
 stock_up && stock_config && [ ! -e "$lock" ] || fail restore_not_confirmed
 echo STOCK_RESTORE=confirmed
}
boot_supported() {
 [ -d /etc/init.d ] && [ -w /etc/init.d ] && [ -r /etc/init.d/rcS ] &&
 grep -Eq '^[[:space:]]*[^#[:space:]].*/etc/init.d/S(\?\?|\[0-9\]\[0-9\])?\*' /etc/init.d/rcS
}
case "$action" in
 trial)
  setup_paths "$release" "$3"
  make_stage
  launch trial
  ;;
 start)
  approved "$3" || fail no_accepted_trial
  next=$(tr -d '-' < /proc/sys/kernel/random/uuid | cut -c1-24)
  setup_paths "$release" "$next"
  make_stage
  launch serve
  ;;
 enable)
  approved "$3" || fail no_accepted_trial
  [ ! -e "$lock" ] && stock_config && stock_up || fail stock_not_ready
  if ! boot_supported; then
   echo BOOT_UNAVAILABLE
   exit 0
  fi
  [ ! -e "$boot" ] && [ ! -L "$boot" ] || fail boot_exists
  [ ! -e "$base/enabled" ] && [ ! -e "$base/client.json" ] || fail already_configured
  # The hook is inert until the activation file is atomically published.
  new=/etc/init.d/.jacob-$3
  [ ! -e "$new" ] && [ ! -L "$new" ] || fail conflict
  trap 'rm -f "$new" "$base/client.new" "$base/enabled.new"' EXIT
  cat > "$base/client.new"
  [ -s "$base/client.new" ] && [ "$(wc -c < "$base/client.new")" -le 8192 ] || fail credentials
  chmod 600 "$base/client.new"
  # Pin all code invoked by init. A read-only filesystem is never remounted.
  {
   echo '#!/bin/sh'
   echo '# jacob-natural managed boot'
   echo "v=$v"
   for f in manager.sh common.sh; do
    echo "[ \"\$(sha256sum \"\$v/$f\" | cut -d ' ' -f1)\" = $(sha "$v/$f") ] || exit 1"
   done
   echo 'case "${1:-start}" in'
   echo " start) nohup setsid sh \"\$v/manager.sh\" supervise $release </dev/null >/dev/null 2>&1 & ;;"
   echo " stop) sh \"\$v/manager.sh\" stop $release ;;"
   echo 'esac'
  } > "$new"
  sh -n "$new"
  chmod 700 "$new"
  sha "$new" > "$base/boot.sha256"
  printf '%s %s\n' "$release" "$3" > "$base/enabled.new"
  mv "$new" "$boot"
  mv "$base/client.new" "$base/client.json"
  mv "$base/enabled.new" "$base/enabled"
  trap - EXIT
  sh "$boot" start
  echo BOOT_HOOK_INSTALLED
  ;;
 supervise)
  # This is the only persistent owner. Starting twice is a no-op.
  mkdir "$supervisor" 2>/dev/null || exit 0
  trap 'rm -f "$supervisor/stop"; rmdir "$supervisor"' EXIT
  selected_now() { plain "$base/enabled" && [ ! -f "$supervisor/stop" ]; }
  while selected_now; do
   read -r selected proof < "$base/enabled"
   [ "$selected" = "$release" ] && approved "$proof" || exit 1
   while ! stock_up || ! unmuted; do
    selected_now || exit 0
    sleep 3
   done
   stock_config && verified || exit 1
   next=$(tr -d '-' < /proc/sys/kernel/random/uuid | cut -c1-24)
   setup_paths "$release" "$next"
   selected_now || exit 0
   [ ! -e "$lock" ] || exit 1
   mkdir "$d"
   cp "$base/client.json" "$d/client.json"
   chmod 600 "$d/client.json"
   echo "$run" > "$base/active.tmp"
   mv "$base/active.tmp" "$base/active"
   if ! selected_now; then rm -f "$d/client.json"; exit 0; fi
   log_target
   sh "$v/controller.sh" "$release" "$run" serve </dev/null >"$log" 2>&1 || :
   selected_now || exit 0
   [ -f "$d/restore" ] && stock_up && stock_config || exit 1
   # Only physical mute is automatically rearmed here. Network recovery lives
   # inside the agent. A hardware or integrity fault leaves stock running.
   if ! unmuted || grep -q '^JACOB_ERROR=muted$' "$d/control.log" || grep -q '^MUTED$' "$d/state" 2>/dev/null; then
    sleep 3
   else
    exit 1
   fi
  done
  ;;
 stop|rollback)
  if plain "$base/enabled"; then
   read -r selected proof < "$base/enabled"
   [ "$selected" = "$release" ] || fail other_owner
   # System shutdown is transient. Only an explicit rollback revokes boot.
   if [ "$action" = rollback ]; then rm -f "$base/enabled"; fi
   if [ -d "$supervisor" ] && [ ! -L "$supervisor" ]; then : > "$supervisor/stop" || :; fi
  fi
  request_stop
  n=0
  while [ -d "$supervisor" ] && [ "$n" -lt 6 ]; do sleep 1; n=$((n+1)); done
  if [ "$action" = rollback ]; then
   if [ -e "$boot" ]; then
    plain "$boot" && [ "$(sha "$boot")" = "$(cat "$base/boot.sha256")" ] || fail foreign_boot_file
    rm -f "$boot"
   fi
   rm -f "$base/client.json" "$base/boot.sha256"
   echo ROLLBACK=stock
  fi
  ;;
 *) fail action;;
esac
