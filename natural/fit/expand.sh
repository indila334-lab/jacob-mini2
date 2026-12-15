#!/bin/sh
# Called only from the verified release directory. Both old inputs are read-only.
set -eu
umask 077
base_agent() {
 # The outer pipe is the reference on fd 3. The inner pipe carries changes.
 gzip -dc voice-agent.gz | (gzip -dc agent.diff.gz | ./compose) 3<&0
}
agent() {
 if [ -f switch.diff.gz ]; then
  # Directly pipe the Pause stream into the second decoder. The old
  # executable never needs a temporary file or a second memory image.
  base_agent | (gzip -dc switch.diff.gz | ./compose) 3<&0
 else
  base_agent
 fi
}
capture() {
 gzip -dc capture.diff.gz | ./compose 3<voice-capture
}
case "${1:-}" in
 --check)
  # No microphone, processes to stop, or scratch executable during installation.
  for name in agent capture; do
   [ "$("$name" | sha256sum | cut -d ' ' -f1)" = "$(cat "$name.sha256")" ] || exit 1
  done
  ;;
 --expand)
  d=$2
  [ -d "$d" ] && [ ! -L "$d" ] || exit 1
  set -C
  for name in agent capture; do
   [ ! -e "$d/$name" ] && [ ! -L "$d/$name" ] || exit 1
   "$name" > "$d/$name"
   [ "$(sha256sum "$d/$name" | cut -d ' ' -f1)" = "$(cat "$name.sha256")" ] || exit 1
  done
  chmod 700 "$d/capture"
  ;;
 *) exit 2;;
esac
