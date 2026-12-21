#!/bin/sh
# Offline service adapter only. No installation or registration in this package.
# Always run as a separate process. Never propagate application failure to init.
(
    [ "${1:-}" = start ] || exit 0
    cd /jacob-duo1 || exit 0
    [ "$(pwd -P)" = /jacob-duo1 ] || exit 0
    [ ! -e DISABLED ] && [ ! -L DISABLED ] || exit 0
    [ -f ENABLED ] && [ ! -L ENABLED ] || exit 0
    [ -f restore.sh ] && [ ! -L restore.sh ] || exit 0
    [ "$(sha256sum restore.sh | cut -d ' ' -f1)" = 78cb2da6d280ba7f84b42a90a6b7f57795812cb0cdfe67bf7dca20b79bccb81c ] || exit 0
    sh ./restore.sh start
) </dev/null >/dev/null 2>&1 || :
exit 0
