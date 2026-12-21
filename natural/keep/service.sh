#!/bin/sh
# Duo1 only. A status query never starts the application.
state() {
    cd /jacob-duo1 && [ "$(pwd -P)" = /jacob-duo1 ] || return 1
    [ ! -e DISABLED ] && [ ! -L DISABLED ] || { echo BLOCKED; return; }
    [ -f ENABLED ] && [ ! -L ENABLED ] &&
      [ "$(cat ENABLED)" = '@RELEASE@' ] || { echo DISABLED; return; }
    [ -f restore.sh ] && [ ! -L restore.sh ] &&
      [ "$(sha256sum restore.sh | cut -d ' ' -f1)" = '@RESTORE@' ] || return 1
    [ -f INSTALL_BOOT ] && [ ! -L INSTALL_BOOT ] &&
      grep -Eq '^[0-9a-f]{64}$' INSTALL_BOOT || return 1
    boot=/proc/sys/kernel/random/boot_id
    grep -Eq '^[0-9a-f-]{36}$' "$boot" || return 1
    now=$(sha256sum "$boot" | cut -d ' ' -f1)
    [ "${#now}" = 64 ] || return 1
    if [ "$now" = "$(cat INSTALL_BOOT)" ]; then echo NEXT_BOOT; else echo ENABLED; fi
}
case "${1:-}" in
 status) state || exit 1;;
 start)
    (
       [ "$(state)" = ENABLED ] || exit 0
       sh /jacob-duo1/restore.sh start
    ) </dev/null >/dev/null 2>&1 || :;;
esac
exit 0
