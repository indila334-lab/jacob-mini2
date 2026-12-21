"""Read-only check of the stock startup convention. No execution of rcS."""
import hashlib
from pathlib import Path
import re
import sys

KEEP = 'a0f0f33ccd5e6f8c7062d25bfe283b2cf2d4f3355d5e272b3abbc057e5f3cca5'
RESTORE = '78cb2da6d280ba7f84b42a90a6b7f57795812cb0cdfe67bf7dca20b79bccb81c'
ORDER = r"""
cd /jacob-duo1
[ "$(pwd -P)" = /jacob-duo1 ] && [ ! -L restore.sh ] &&
 [ "$(sha256sum restore.sh | cut -d ' ' -f1)" = '@RESTORE@' ] || exit 91
[ ! -e ENABLED ] && [ ! -L ENABLED ] && [ ! -e DISABLED ] && [ ! -L DISABLED ] || exit 92
sh restore.sh check
test -x /etc/init.d/rcS && echo RCS_EXEC=yes || echo RCS_EXEC=no
test -x /etc/init.d/S99quasar && echo QUASAR_ENTRY=yes || echo QUASAR_ENTRY=no
if [ -r /proc/sys/kernel/random/boot_id ] && grep -Eq '^[0-9a-f-]{36}$' /proc/sys/kernel/random/boot_id; then echo BOOT_ID=yes; else echo BOOT_ID=no; fi
if [ -r /etc/inittab ]; then
 awk -F: '$0 !~ /^[ \t]*#/ && $3=="sysinit" && $4 ~ /\/etc\/init.d\/rcS/ {n++} END {print "SYSINIT=" n+0}' /etc/inittab
else echo SYSINIT=default; fi
sha256sum /etc/init.d/rcS | cut -d ' ' -f1
awk '/^[ \t]*#/ {next}
 /\/etc\/init.d\/S/ {print "LOOP",NR,$0}
 /start/ && /\$/ {print "CALL",NR,$0}
 /[.]sh\)|^[ \t]*case[ \t]|^[ \t]*done[ \t]*$/ {print "CASE",NR,$0}
' /etc/init.d/rcS
"""

def info(text):
    lines=text.splitlines()
    if len(lines)<6 or lines[0]!='CHECKED_DISABLED' or not re.fullmatch('[a-f0-9]{64}',lines[5]):
        raise ValueError
    for line,pat in zip(lines[1:5],('RCS_EXEC','QUASAR_ENTRY','BOOT_ID','SYSINIT')):
        if not re.fullmatch(pat+'=(?:yes|no|default|[0-9]+)',line):
            raise ValueError
    result=lines[:5]+['RCS_SHA256='+lines[5]]
    for line in lines[6:30]:
        tag,num,s=line.split(None,2)
        if tag not in ('LOOP','CALL','CASE') or not num.isdigit():
            raise ValueError
        s=s.strip().split('#')[0].strip()
        # Output only the small dispatcher grammar. No raw init script.
        safe=r"""(?:for\s+\w+\s+in\s+/etc/init\.d/S(?:\?\?|\[0-9\]\[0-9\])?\*\s*;?\s*(?:do)?|(?:sh\s+)?["']?\$\{?\w+\}?["']?\s+start(?:\s*;{1,2})?|case\s+"?\$\w+"?\s+in|\*\.sh\)|done)"""
        result.append(f'{tag} {num} '+(s if re.fullmatch(safe,s) else 'OTHER'))
    return '\n'.join(result)


def main():
    archive=Path.home()/'Jacob-Keep1b.zip'
    if archive.is_symlink() or hashlib.sha256(archive.read_bytes()).hexdigest()!=KEEP:
        sys.exit('KEEP_ZIP_MISMATCH')
    sys.path.insert(0,str(archive))
    import audit as a
    ref=a.json.loads(a.REF.read_bytes())
    a.require(ref['release']==a.RELEASE,'REFERENCE')
    print(a.probe(ref['run']))
    print(info(a.remote(ORDER.replace('@RESTORE@',RESTORE)).decode('utf-8')))


if __name__=='__main__':
    try:
        main()
    except Exception:
        sys.exit('ORDER_UNKNOWN')
