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
"""
DEFAULT = PROBE + r"""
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


SPACE = PROBE + r"""
# Resolve directory symlinks before comparing with the mount table.
volume() {
 tag=$1
 target=$(cd -P "$2" 2>/dev/null && pwd -P) || target=
 if [ -z "$target" ]; then echo "${tag}_PATH=UNKNOWN"; return; fi
 if [ "$target" = "$2" ]; then echo "${tag}_PATH=DIRECT"; else echo "${tag}_PATH=LINK"; fi
 df -k "$target" 2>/dev/null | awk -v t="$tag" 'END {
 if (NF>=5 && $(NF-2) ~ /^[0-9]+$/ && $(NF-4) ~ /^[0-9]+$/) {
 print t"_TOTAL_KIB=" $(NF-4); print t"_KIB=" $(NF-2)
 } else {print t"_TOTAL_KIB=UNKNOWN"; print t"_KIB=UNKNOWN"}}'
 awk -v p="$target" -v t="$tag" '($2=="/" || $2==p || index(p,$2"/")==1) && length($2)>=n {
 n=length($2); k=($4 ~ /(^|,)rw(,|$)/?"RW":($4 ~ /(^|,)ro(,|$)/?"RO":"UNKNOWN"))
 f=$3; m=($2=="/"?"ROOT":($2=="/bkupgrade"?"BACKUP":"OTHER"))
 } END {print t"_FS=" (k ? k : "UNKNOWN");print t"_TYPE=" (f ~ /^(ubifs|squashfs|ext[234]|overlay|tmpfs|ramfs|jffs2|erofs)$/ ? f : "OTHER");print t"_MOUNT=" (m ? m : "UNKNOWN")}' /proc/mounts
}
volume DATA /data/opt
volume INIT /etc/init.d
if [ -d /data/opt/jacob-natural ] && [ ! -L /data/opt/jacob-natural ]; then
 du -sk /data/opt/jacob-natural 2>/dev/null | awk '$1 ~ /^[0-9]+$/ {print "APP_KIB=" $1}'
fi
"""
SPACE_FIELDS = {
    'VERSION': 'EXACT_46|UNKNOWN|DIFFERENT',
    'APP_KIB': '[0-9]{1,10}',
    **{k+'_'+part: rule for k in ('DATA','INIT') for part,rule in {
        'KIB':'[0-9]{1,10}|UNKNOWN', 'TOTAL_KIB':'[0-9]{1,10}|UNKNOWN',
        'FS':'RO|RW|UNKNOWN', 'TYPE':'ubifs|squashfs|ext[234]|overlay|tmpfs|ramfs|jffs2|erofs|OTHER',
        'MOUNT':'ROOT|BACKUP|OTHER|UNKNOWN', 'PATH':'DIRECT|LINK|UNKNOWN'}.items()},
}


def clean(raw, space=False):
    fields = SPACE_FIELDS if space else FIELDS
    result = {}
    for line in raw.decode('ascii').splitlines():
        key, _, val = line.partition('=')
        if key in result or key not in fields or not re.fullmatch(fields[key], val):
            raise ValueError
        result[key] = val
    required = {'VERSION'}
    if result.get('VERSION') == 'EXACT_46':
        required = set(fields)
        if space:
            required.discard('APP_KIB')
            for tag in ('DATA','INIT'):
                if result.get(tag+'_PATH') == 'UNKNOWN':
                    required -= {tag+'_'+key for key in ('FS','TYPE','KIB','TOTAL_KIB','MOUNT')}
            if 'APP_KIB' in result:
                required.add('APP_KIB')
    if result.keys()!=required:
        raise ValueError
    return result


def connection(home, space=False):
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
            '-oConnectTimeout=8','-i',str(key),'-p','2222','root@'+str(ip),'sh -c '+shlex.quote(SPACE if space else DEFAULT)]


def main():
    space = sys.argv[1:] == ['--space']
    print('Mini 2 · только чтение. Без установки, обновления и перезапуска.')
    try:
        proc = subprocess.run(connection(Path.home(), space), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=True, timeout=35)
        result = clean(proc.stdout, space)
    except (ValueError, EOFError, OSError, subprocess.SubprocessError):
        sys.exit('Не удалось сверить данные. Ничего не меняли.')
    for key, value in result.items():
        print(key+'='+value)
    print('Автообновление не проверено. Колонку не перезагружайте.')


if __name__ == '__main__':
    main()
