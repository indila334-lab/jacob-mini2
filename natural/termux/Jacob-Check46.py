"""Read-only compatibility check for the owner's Mini 2. Never runs init or an updater."""
import ipaddress
from pathlib import Path
import re
import shlex
import subprocess
import sys

PROBE = r"""
export LC_ALL=C
v=$(cat /system/vendor/quasar/version_full 2>/dev/null)
case "$v" in
  0.369.1.46.4778262943.20261013.299) echo VERSION=EXACT_46;;
  '') echo VERSION=UNKNOWN; exit 0;;
  *) echo VERSION=DIFFERENT; exit 0;;
esac
free_kib() {
 n=$(df -k "$1" 2>/dev/null | awk 'END {print $(NF-2)}')
 case "$n" in ''|*[!0-9]*) echo UNKNOWN;; *) echo "$n";; esac
}
echo DATA_KIB=$(free_kib /data/opt)
echo INIT_KIB=$(free_kib /etc/init.d)
echo RAM_KIB=$(free_kib /dev/shm)
mount_kind() {
 awk -v p="$1" '($2=="/" || $2==p || index(p,$2"/")==1) && length($2)>=n {
 n=length($2); k=($3=="tmpfs" || $3=="ramfs" || $3=="overlay")?"UNPROVEN":($4 ~ /(^|,)rw(,|$)/?"RW":"RO")
 } END {print k ? k : "UNKNOWN"}' /proc/mounts
}
echo DATA_FS=$(mount_kind /data/opt)
echo INIT_FS=$(mount_kind /etc/init.d)
if [ -r /etc/init.d/rcS ] && grep -Eq '^[[:space:]]*[^#[:space:]].*/etc/init.d/S(\?\?|\[0-9\]\[0-9\])?\*' /etc/init.d/rcS; then
 echo START_PATTERN=SEEN
else echo START_PATTERN=UNKNOWN; fi
if [ -e /etc/init.d/S99zzjacob ] || [ -L /etc/init.d/S99zzjacob ] || [ -e /data/opt/jacob-natural/enabled ]; then
 echo JACOB_START=OCCUPIED
else echo JACOB_START=NOT_SEEN; fi
id=a5daf865314521701160ac38230b77ab23836c6eb9eaf34a3bae337d3974938f
base=/data/opt/jacob-natural/versions/$id
if (cd "$base" && [ ! -L SHA256SUMS ] && [ "$(sha256sum SHA256SUMS | cut -d ' ' -f1)" = "$id" ] &&
    sha256sum -c SHA256SUMS) >/dev/null 2>&1; then
 echo SWITCH2=VERIFIED
else echo SWITCH2=UNVERIFIED; fi
"""
FIELDS = {
    'VERSION': 'EXACT_46|UNKNOWN|DIFFERENT',
    'START_PATTERN': 'SEEN|UNKNOWN',
    'JACOB_START': 'OCCUPIED|NOT_SEEN',
    'SWITCH2': 'VERIFIED|UNVERIFIED',
    **{k+'_KIB': r'[0-9]{1,10}|UNKNOWN' for k in ('DATA','INIT','RAM')},
    **{k+'_FS': 'RO|RW|UNPROVEN|UNKNOWN' for k in ('DATA','INIT')},
}


def clean(raw):
    result = {}
    for line in raw.decode('ascii').splitlines():
        key, _, val = line.partition('=')
        if key in result or key not in FIELDS or not re.fullmatch(FIELDS[key], val):
            raise ValueError
        result[key] = val
    if 'VERSION' not in result or result.keys() != (FIELDS.keys() if result['VERSION']=='EXACT_46' else {'VERSION'}):
        raise ValueError
    return result


def connection(home):
    key = home/'alice-mini2-phone'
    old = home/'jacob-r4diag/r4diag-phone.sh'
    if not key.is_file() or key.is_symlink():
        raise ValueError
    match = None
    if old.is_file() and not old.is_symlink():
        match = re.search(rb'-p 2222 root@([0-9.]+)\s',old.read_bytes())
    ip = ipaddress.IPv4Address(match[1].decode() if match else input('IPv4 Mini 2: ').strip())
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_link_local:
        raise ValueError
    return ['ssh','-F','/dev/null','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oIdentitiesOnly=yes',
            '-oConnectTimeout=8','-i',str(key),'-p','2222','root@'+str(ip),'sh -c '+shlex.quote(PROBE)]


def main():
    print('Mini 2 · только чтение. Без установки, обновления и перезапуска.')
    try:
        proc = subprocess.run(connection(Path.home()), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=35)
        result = clean(proc.stdout)
    except (ValueError, EOFError, OSError, subprocess.SubprocessError):
        sys.exit('Не удалось сверить данные. Ничего не меняли.')
    for key, value in result.items():
        print(key+'='+value)
    print('Автообновление не проверено. Колонку не перезагружайте.')


if __name__ == '__main__':
    main()
