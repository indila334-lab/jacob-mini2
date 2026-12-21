#!/bin/sh
# Dormant Duo1 application entry point. Never registered by the installer.
# A future system service must run this asynchronously, after stock startup.
set -eu
umask 077
ulimit -c 0
export LC_ALL=C
root=/jacob-duo1
release=@RELEASE@
lock=/dev/shm/jacob-independent-capture.lock
cd "$root"
[ "$(pwd -P)" = "$root" ] && [ "$(ls -ldn . | awk '{print $1,$3}')" = 'drwx------ 0' ] || exit 51
plain() { [ -f "$1" ] && [ ! -L "$1" ]; }
allowed() {
 plain ENABLED && [ "$(cat ENABLED)" = "$release" ] &&
 [ ! -e DISABLED ] && [ ! -L DISABLED ]
}
ready() {
 pidof maind >/dev/null 2>&1 && pidof quasar_launcher2 >/dev/null 2>&1 &&
 [ -r /system/vendor/quasar/quasar.cfg ] && [ -r /etc/ssl/certs/ca-certificates.crt ] &&
 [ "$(cat /sys/class/gpio/gpio414/value)" = 1 ] &&
 [ -r /proc/asound/card0/pcm0p/sub0/status ]
}
free_audio() {
 [ ! -e "$lock" ] && [ ! -L "$lock" ] || return 1
 for p in $(pidof agent 2>/dev/null || :); do
  exe=$(readlink "/proc/$p/exe" 2>/dev/null) || return 1
  case "$exe" in /dev/shm/jacob-ram.*/kit/agent*) return 1;; esac
 done
}
verify() {
 [ "$(cat /system/vendor/quasar/version_full)" = '@FW@' ] || exit 52
 for cmd in sha256sum sh gzip cut pidof mkdir ln mv rm rmdir setsid nohup awk cat ls readlink sleep df wc tr date chmod; do
  command -v "$cmd" >/dev/null || exit 53
 done
 for f in client.json agent.gz house.sh.gz pcm-output-armhf.gz SHA256SUMS.gz restore.sh LOCAL.sha256; do
  plain "$f" && [ "$(ls -ldn "$f" | awk '{print $1,$3}')" = '-r-------- 0' ] || exit 54
 done
 sha256sum -c LOCAL.sha256 >/dev/null || exit 55
 [ -s client.json ] && [ "$(wc -c < client.json)" -le 8192 ] || exit 56
 while read -r name size pin; do
  [ "$(gzip -dc "$name.gz" | wc -c)" -eq "$size" ] &&
   [ "$(gzip -dc "$name.gz" | sha256sum | cut -d ' ' -f1)" = "$pin" ] || exit 57
 done <<'PINS'
@PINS@
PINS
 gzip -dc house.sh.gz | sh -n || exit 58
 [ -d /dev/shm ] && [ ! -L /dev/shm ] &&
 awk '$2=="/dev/shm" && $3=="tmpfs" && $4 !~ /(^|,)(ro|noexec)(,|$)/ {ok=1} END{exit !ok}' /proc/mounts || exit 59
 [ -r /proc/sys/kernel/random/uuid ] || exit 60
}
case "${1:-}" in
 check)
  verify
  if allowed; then exit 61; fi
  echo 'CHECKED_DISABLED'
  exit 0;;
 start)
  allowed || exit 0
  # Return to the boot dispatcher immediately. The worker has no retry loop.
  nohup setsid sh "$root/restore.sh" worker </dev/null >/dev/null 2>&1 &
  exit 0;;
 worker) allowed && free_audio || exit 0;;
 *) exit 2;;
esac
verify
count=0
until ready; do
 allowed && free_audio || exit 0
 [ "$count" -lt 90 ] || exit 62
 count=$((count+1))
 sleep 2
done
available=$(df -k /dev/shm | awk 'END{print $(NF-2)}')
memory=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
[ "$available" -ge 9572 ] && [ "$memory" -ge 25572 ] || exit 63
run=$(tr -d '-' < /proc/sys/kernel/random/uuid | cut -c1-24)
case "$run" in *[!0-9a-f]*) exit 64;; esac
[ "${#run}" = 24 ] || exit 64
b=/dev/shm/jacob-ram.$run
v=$b/kit
allowed && free_audio && ready || exit 0
mkdir "$b" || exit 65
mkdir "$v" "$b/work"
set -C
for name in agent house.sh pcm-output-armhf SHA256SUMS; do
 gzip -dc "$name.gz" > "$v/$name"
done
[ "$(sha256sum "$v/SHA256SUMS" | cut -d ' ' -f1)" = "$release" ] || exit 66
(cd "$v" && sha256sum -c SHA256SUMS >/dev/null) || exit 67
chmod 500 "$v/agent" "$v/pcm-output-armhf" "$v/house.sh"
chmod 400 "$v/SHA256SUMS"
echo "$release" > "$b/release"
allowed && ready && free_audio || exit 0
# Original Duo controller claims the same exclusive lock before invoking the agent.
cd "$v"
exec sh "$v/house.sh" trial "$release" "$run" < "$root/client.json"
