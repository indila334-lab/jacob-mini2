"""Register the preserved Duo1 only. Never invoke start, stop, or reboot."""
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import audit as a
    from .order import RESTORE
else:
    import audit as a
    from order import RESTORE

RCS = 'dc1615df9f2012b20b81ffad8e07e16293039ba7fd897854ca3646d6cfea0c0f'


def resource(name):
    if __name__ == '__main__' and sys.argv[0].endswith('.zip'):
        with zipfile.ZipFile(sys.argv[0]) as z:
            return z.read(name).decode()
    return Path(__file__).with_name(name).read_text()


SERVICE = resource('service.sh').replace('@RELEASE@', a.RELEASE).replace('@RESTORE@', RESTORE)
DISABLE = resource('disable.sh')
COMMON = r"""
cd /jacob-duo1
[ "$(pwd -P)" = /jacob-duo1 ] && [ "$(ls -ldn . | awk '{print $1,$3}')" = 'drwx------ 0' ] || exit 71
entry=/etc/init.d/S99zzjacob
boot=/proc/sys/kernel/random/boot_id
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
matches() {
 [ -f "$1" ] && [ ! -L "$1" ] &&
 [ "$(sha256sum "$1" | cut -d ' ' -f1)" = "$2" ]
}
known() {
 matches "$entry" @SERVICE@ && [ -x "$entry" ] &&
 [ "$(ls -ldn "$entry" | awk '{print $1,$3}')" = '-rwx------ 0' ]
}
status() {
 known || exit 72
 result=$(sh "$entry" status) || exit 73
 case "$result" in BLOCKED|DISABLED|ENABLED|NEXT_BOOT) echo "BOOT=$result";; *) exit 74;; esac
}
""".replace('@SERVICE@', a.digest(SERVICE.encode()))

INSTALL = r"""
matches restore.sh @RESTORE@ && matches /etc/init.d/rcS @RCS@ &&
 [ -x /etc/init.d/rcS ] && [ -x /etc/init.d/S99quasar ] &&
 [ "$(cd /etc/init.d && pwd -P)" = /etc/init.d ] || exit 75
awk -F: '$0 !~ /^[ \t]*#/ && $3=="sysinit" && index($4,"/etc/init.d/rcS") {n++} END {exit n!=1}' /etc/inittab || exit 76
awk '$2=="/" && $3=="ubifs" && $4 ~ /(^|,)rw(,|$)/ {ok=1} END{exit !ok}' /proc/mounts &&
 [ "$(df -k / | awk 'END{print $(NF-2)}')" -ge 6464 ] || exit 77
grep -Eq '^[0-9a-f-]{36}$' "$boot" || exit 78
for item in "$entry" ENABLED DISABLED DISABLE_TESTED INSTALL_BOOT duo-init; do absent "$item" || exit 79; done
identity() {
 live
 pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null || exit 80
 ticks=$(awk '{print $22}' "/proc/$pid_match/stat")
 [ -n "$ticks" ] || exit 81
 current="$pid_match.$ticks"
}
identity
original=$current
set -C
sha256sum "$boot" | cut -d ' ' -f1 > INSTALL_BOOT
grep -Eq '^[0-9a-f]{64}$' INSTALL_BOOT || exit 82
cat > duo-init <<'DUO_SERVICE'
@BODY@DUO_SERVICE
matches duo-init @SERVICE@ && sh -n duo-init &&
 [ "$(sh ./duo-init status)" = DISABLED ] || exit 83
# Create the real veto before publishing either the entry or its permission.
(
@DISABLE@
)
echo "$rel" > ENABLED
[ "$(cat ENABLED)" = "$rel" ] && [ "$(sh ./duo-init status)" = BLOCKED ] || exit 84
[ "$(sh restore.sh check)" = CHECKED_DISABLED ] || exit 85
chmod 700 duo-init
absent "$entry" && ln duo-init "$entry" || exit 86
known && [ "$(sh "$entry" status)" = BLOCKED ] || exit 87
identity
[ "$current" = "$original" ] && absent DISABLE_TESTED || exit 88
# Move only our newly created empty test flag. No existing files are replaced.
trap 'if absent DISABLED; then : > DISABLED; fi' EXIT
mv DISABLED DISABLE_TESTED
[ "$(sh "$entry" status)" = NEXT_BOOT ] && known || exit 89
identity
[ "$current" = "$original" ] || exit 90
trap - EXIT
echo ENTRY=VERIFIED
echo VETO=TESTED
echo LIVE=DUO1_SAME_PROCESS
echo ALICE=UP
status
""".replace('@RESTORE@', RESTORE).replace('@RCS@', RCS).replace('@BODY@', SERVICE).replace(
    '@SERVICE@', a.digest(SERVICE.encode())).replace('@DISABLE@', DISABLE)


def command(mode):
    if mode == '--status':
        return COMMON + 'if absent "$entry"; then echo BOOT=UNREGISTERED; else status; fi\n'
    if mode == '--disable':
        return COMMON + 'known && [ -f DISABLE_TESTED ] || exit 91\n(\n' + DISABLE + '\n)\nstatus\n'
    a.require(mode == '--enable', 'MODE')
    ref = a.json.loads(a.REF.read_bytes())
    a.require(ref['release'] == a.RELEASE, 'REFERENCE')
    return COMMON + 'if ! absent "$entry"; then status; exit 0; fi\n' + a.live(ref['run']) + INSTALL


def main():
    a.require(len(sys.argv) == 2, 'MODE')
    out = a.remote(command(sys.argv[1])).decode('ascii').strip()
    # disable.sh prints one bare line during both the veto test and opt-out.
    # Do not mistake its test acknowledgement for the final permission.
    if out.startswith("NEXT_START_DISABLED\n"):
        out = out.split("\n", 1)[1]
    a.require(a.re.fullmatch(r'(?:[A-Z_]+=[A-Z0-9_]+\n)*BOOT=(?:UNREGISTERED|DISABLED|BLOCKED|ENABLED|NEXT_BOOT)',out), 'STATUS')
    print(out)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit('BOOT_UNKNOWN')
