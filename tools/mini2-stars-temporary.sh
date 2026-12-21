#!/bin/sh
# Mini 2: star-like twinkling using clock SEGMENTS, based on the verified
# 2026-12-01 Digital Snow. Temporary live preview only; never auto-start.
# This script MUST run on the owner's Mini 2 as root over trusted SSH.
set -eu

LED=/sys/class/leds
[ "$(id -u)" = 0 ] || { echo "STARS=REQUIRES_ROOT"; exit 2; }
[ -f /system/vendor/quasar/quasar.cfg ] || { echo "STARS=NOT_STATION"; exit 2; }
[ -d "$LED/mini2:white:clockA1" ] && [ -d "$LED/mini2:white:clockG4" ] || {
  echo "STARS=WRONG_LED_LAYOUT"; exit 2;
}

# Another old test animation writes the same LEDs. Refuse rather than interfere.
for marker in /tmp/leon_rain.pid /tmp/leon_rain_v2.pid /tmp/leon_rain_fade.pid \
              /tmp/leon_snow_slow.pid; do
  [ -r "$marker" ] || continue
  pid=$(cat "$marker" 2>/dev/null || true)
  case "$pid" in ''|*[!0-9]*) continue;; esac
  if kill -0 "$pid" 2>/dev/null; then
    echo "STARS=EXISTING_ANIMATION; stop previous effect separately: $marker"
    exit 3
  fi
done

WORK=$(mktemp -d /tmp/leon-stars.XXXXXX)
STATE="$WORK/brightness"
: > "$STATE"
restore() {
  if [ -f "$STATE" ]; then
    while IFS='|' read -r p old max idx col; do
      [ -n "$p" ] && printf '%s\n' "$old" > "$p" 2>/dev/null || true
    done < "$STATE"
  fi
  rm -f "$STATE"
  rmdir "$WORK" 2>/dev/null || true
  echo "STARS=RESTORED"
}
trap restore EXIT
trap 'exit 130' INT TERM HUP

# Four seven-segment digit cells, NOT a pixel matrix; save all touched values.
idx=0
for col in 1 2 3 4; do
  for seg in A B C D E F G; do
    idx=$((idx + 1))
    p="$LED/mini2:white:clock$seg$col/brightness"
    maxpath="$LED/mini2:white:clock$seg$col/max_brightness"
    [ -w "$p" ] && [ -r "$maxpath" ] || { echo "STARS=LED_NOT_WRITABLE"; exit 4; }
    old=$(cat "$p") || exit 4
    max=$(cat "$maxpath") || exit 4
    case "$old:$max" in *[!0-9:]*|'':*) echo "STARS=BAD_BRIGHTNESS"; exit 4;; esac
    [ "$max" -gt 0 ] || { echo "STARS=BAD_MAX"; exit 4; }
    printf '%s|%s|%s|%s|%s\n' "$p" "$old" "$max" "$idx" "$col" >> "$STATE"
  done
done
echo "STARS=STARTED"
echo "STARS_MODE=TWINKLE_FADE; DIGITS=4; SEGMENTS=28; TEMP_ONLY=YES"

# Four slightly different periods, independent pseudo-random phases.
# Percent intensity is continuously varied between 0 and ~90; hardware
# brightness is scaled by EACH LED's max_brightness, not assumed 255.
tick=0
while [ "$tick" -lt 150 ]; do
  while IFS='|' read -r p old max idx col; do
    case "$col" in
      1) period=37;; 2) period=41;; 3) period=43;; 4) period=47;;
    esac
    phase=$(((tick + idx * 7 + idx * idx * 3) % period))
    peak=$((46 + (idx * 13) % 46))
    case "$phase" in
      0) percent=$((peak / 10));;
      1) percent=$((peak / 4));;
      2) percent=$((peak * 3 / 5));;
      3) percent=$peak;;
      4) percent=$((peak * 3 / 5));;
      5) percent=$((peak / 3));;
      6) percent=$((peak / 8));;
      *) percent=0;;
    esac
    value=$((max * percent / 100))
    printf '%s\n' "$value" > "$p" || exit 5
  done < "$STATE"
  tick=$((tick + 1))
  sleep 0.18
done
echo "STARS=FINISHED"
