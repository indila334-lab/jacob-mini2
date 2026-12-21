#!/bin/sh
# Owner opt-out. Only creates a new veto file, never stops a running session.
set -eu
umask 077
cd /jacob-duo1
[ "$(pwd -P)" = /jacob-duo1 ] &&
 [ "$(ls -ldn . | awk '{print $1,$3}')" = 'drwx------ 0' ] || exit 1
[ -f restore.sh ] && [ ! -L restore.sh ] || exit 1
[ "$(sha256sum restore.sh | cut -d ' ' -f1)" = 78cb2da6d280ba7f84b42a90a6b7f57795812cb0cdfe67bf7dca20b79bccb81c ] || exit 1
[ ! -L DISABLED ] || exit 1
if [ ! -e DISABLED ]; then
 set -C
 : > DISABLED
fi
[ -f DISABLED ] && [ ! -L DISABLED ] || exit 1
echo NEXT_START_DISABLED
