#!/bin/sh
set -eu
umask 077
cd "${0%/*}"
. ./common.sh
setup_paths "$1" "$2"
owned_lock && owner_alive "$d/owner" || exit 1
echo "$$ $(ident "$$")" > "$d/guard.tmp"
mv "$d/guard.tmp" "$d/guard"
old=; idle=0
while owned_lock; do
 [ ! -f "$d/finished" ] || exit 0
 if ! owner_alive "$d/owner"; then break; fi
 # Only a progress stall has a timeout. No total conversation deadline.
 now=$(cat "$d/watch" 2>/dev/null || :)
 if [ "$now" = "$old" ]; then idle=$((idle+1)); else old=$now; idle=0; fi
 if [ "$idle" -gt 90 ]; then
  # The controller may spend up to 45 seconds verifying stock on TERM.
  if owner_alive "$d/owner"; then kill -TERM "$opid" 2>/dev/null || :; fi
  n=0
  while owner_alive "$d/owner" && [ "$n" -lt 60 ]; do sleep 1; n=$((n+1)); done
  stop_owned "$d/owner" || exit 1
  break
 fi
 sleep 1
done
owned_lock || exit 0
if restore_stock; then
 echo confirmed > "$d/guardian-result"
 unlock || :
else
 echo failed > "$d/guardian-result"
fi
