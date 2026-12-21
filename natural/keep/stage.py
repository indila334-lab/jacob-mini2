"""Install the pinned private copy ONLY. No registration, launch or removal."""
import io
import tarfile
if __package__:
    from . import audit as a
else:
    import audit as a
from pathlib import Path

BASE = '/jacob-duo1'
OVERHEAD_KIB = 128
FLOOR_KIB = 2048


def runner():
    return (TEMPLATE.replace('@RELEASE@', a.RELEASE).replace('@FW@', a.FW)
            .replace('@PINS@', '\n'.join(f'{name} {n} {pin}' for name,(n,pin) in a.PINS.items()))).encode()


TEMPLATE = Path(__file__).with_name('restore.sh').read_text()


def package(files, private):
    a.require(set(files)==set(a.PINS) and 0<len(private)<=8192,'CONTENT')
    for key,body in files.items():
        a.require((len(body),a.digest(body))==a.PINS[key],'KIT')
    items={name+'.gz':a.gzip.compress(data,9,mtime=0) for name,data in files.items()}
    items['client.json']=private
    items['restore.sh']=runner()
    items['LOCAL.sha256']=a.manifest(items)
    return items


def capacity(items):
    blocks=sum((len(v)+4095)//4096*4 for v in items.values())
    # Budget max config and script even when actual bytes fit in less.
    slot=max(4160,blocks)+OVERHEAD_KIB
    return blocks,slot,2*slot+FLOOR_KIB


def stream(items):
    data=io.BytesIO()
    with tarfile.open(fileobj=data,mode='w',format=tarfile.USTAR_FORMAT) as tar:
        for name,body in sorted(items.items()):
            entry=tarfile.TarInfo(name)
            entry.mode=0o400
            entry.size=len(body)
            tar.addfile(entry,io.BytesIO(body))
    return data.getvalue()


PRE=r"""
[ "$(id -u)" = 0 ] || exit 70
awk '$2=="/" {ok=($3=="ubifs" && $4 ~ /(^|,)rw(,|$)/)} END{exit !ok}' /proc/mounts || exit 71
[ "$(ls -ldn / | awk '{print $3}')" = 0 ] || exit 72
[ ! -e /etc/init.d/S99zzjacob ] && [ ! -L /etc/init.d/S99zzjacob ] || exit 73
[ ! -L "$dest" ] || exit 74
[ -r /proc/sys/kernel/random/uuid ] || exit 75
awk '$2=="/dev/shm" && $3=="tmpfs" && $4 !~ /(^|,)(ro|noexec)(,|$)/ {ok=1} END{exit !ok}' /proc/mounts || exit 76
"""
NEW=r"""
[ ! -e "$dest" ] && [ ! -L "$dest" ] || exit 77
available=$(df -k / | awk 'END {print $(NF-2)}')
[ "$available" -ge "$need" ] || exit 78
mkdir "$dest" || exit 79
cd "$dest"
[ "$(pwd -P)" = "$dest" ] && [ "$(ls -ldn . | awk '{print $1,$3}')" = 'drwx------ 0' ] || exit 80
tar -xf - || exit 81
"""
VERIFY=r"""
cd "$dest"
[ "$(pwd -P)" = "$dest" ] && [ "$(ls -ldn . | awk '{print $1,$3}')" = 'drwx------ 0' ] || exit 82
[ ! -e ENABLED ] && [ ! -L ENABLED ] || exit 83
[ -f LOCAL.sha256 ] && [ ! -L LOCAL.sha256 ] &&
 [ "$(sha256sum LOCAL.sha256 | cut -d ' ' -f1)" = "$index" ] || exit 84
sha256sum -c LOCAL.sha256 >/dev/null || exit 85
@SIZES@
sh -n restore.sh || exit 86
sh restore.sh check
live
[ "$first" = "$pid_match" ] || exit 87
df -k / | awk 'END{ print "AFTER_KIB=" $(NF-2) }'
"""


def stage(result):
    run,report,files,private=result
    items=package(files,private)
    blocks,slot,need=capacity(items)
    print(f'PLAN_KIB files={blocks} slot={slot} replace={slot} reserve={FLOOR_KIB} need={need}',flush=True)
    lines=report.splitlines()
    a.require('ROOT=RW UBIFS' in lines and 'HOOK=ABSENT' in lines,'NO_STAGE')
    first='DEST=NEW' in lines
    a.require(first or 'DEST=EXISTS' in lines,'DEST')
    free=int(next(k.split('=')[1] for k in lines if k.startswith('FREE_KIB=')))
    a.require(not first or free>=need,'NO_SPACE')
    checks='\n'.join(f'[ -f {name} ] && [ ! -L {name} ] && [ "$(wc -c < {name})" -eq {len(data)} ] || exit 88'
                     for name,data in items.items())
    tools="tar ls gzip sha256sum sh cut pidof mkdir ln mv rm rmdir setsid nohup awk cat readlink sleep df wc tr date chmod id"
    missing=a.remote('for t in '+tools+'; do command -v "$t" >/dev/null || echo "$t"; done').decode('ascii').split()
    a.require(all(t in tools.split() for t in missing),'TOOL_CHECK')
    a.require(not missing,'MISSING_'+'_'.join(missing))
    cmd=a.live(run)+f'\nfirst=$pid_match\ndest={BASE}\nneed={need}\nindex={a.digest(items["LOCAL.sha256"])}\n'
    cmd+=PRE+(NEW if first else '')+VERIFY.replace('@SIZES@',checks)
    output=a.remote(cmd,stream(items) if first else b'').decode('ascii').strip()
    match=a.re.fullmatch(r'CHECKED_DISABLED\nAFTER_KIB=([0-9]+)',output)
    a.require(match,'NO_RECEIPT')
    print('COPY=VERIFIED' if first else 'COPY=ALREADY_VERIFIED')
    print('FILES=7 SHA256=OK RAW_DUO1=OK BOOT=DISABLED LIVE=DUO1')
    print('AFTER_KIB='+match[1])
    if int(match[1])<slot+FLOOR_KIB:
        print('RESERVE_LOW · Оставить отключённым. Ничего не удалять.')


if __name__=='__main__':
    a.guarded(lambda: stage(a.audit()))
