"""Audit an existing Duo1 only. No device writes, new trial, or audio access."""
import gzip
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import zipfile
from urllib.parse import urlsplit

FW = '0.369.1.46.4778262943.20261013.299'
RELEASE = '3d3ccf1a86733571ba324e116bc652a5db90af8eb4dcefde9fcad6aef2203ee5'
SOURCE = 'e73973234e0226672320d8deffd3627bd592c4b4cc776c0e1ef0eb91c663f374'
ARCHIVE = 'b690bd9bd5e954fcbcd60af42d98ff54e24fd27bd2821f599e7a3ab2dab489bd'
PHONE = '4c566c499d80d7f1be6111453a81d91751b09f077be506f14052140d1a6f1705'
PINS = {
    'agent': (8716412,'ff67f0b5aa89b210ea9a762ed54a28af8b96346dd0f2d878b7936d2dbd0d8cfb'),
    'house.sh': (4037,'c8afbc0591b77de73499c7c04bf3243b8f2996ccd1c1d83bcee26648511df89e'),
    'pcm-output-armhf': (875164,'0948f9ffda5ca75d44a4d9a4ce410abdbe6f68653a20dab750f38da12a30267c'),
    'SHA256SUMS': (230, RELEASE),
}
HOME = Path.home()
STORE = HOME/'jacob-working/natural/ram'
KIT = STORE/'kits'/RELEASE/SOURCE
REF = STORE/('house-'+RELEASE+'.json')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest(items):
    return ''.join(f'{digest(data)}  {name}\n' for name,data in sorted(items.items())).encode()


def require(ok, label):
    if not ok:
        raise SystemExit('KEEP_STOP='+label)


def regular(path):
    return not path.is_symlink() and path.is_file() and path.stat().st_uid == os.getuid()


def transport():
    key=HOME/'alice-mini2-phone'
    old=HOME/'jacob-r4diag/r4diag-phone.sh'
    require(regular(key) and regular(old),'PHONE_LINK')
    match=re.search(rb'-p 2222 root@([0-9.]+)\s', old.read_bytes())
    require(match,'PHONE_ADDRESS')
    addr=ipaddress.IPv4Address(match[1].decode())
    require(any(addr in ipaddress.ip_network(n) for n in ('10.0.0.0/8','192.168.0.0/16','172.16.0.0/12')),'LOCAL_ONLY')
    return ['ssh','-F','/dev/null','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes',
            '-oIdentitiesOnly=yes','-oConnectTimeout=8','-i',str(key),'-p','2222','root@'+str(addr)]


def remote(script,data=b''):
    cmd='sh -c '+shlex.quote('set -eu\nexport LC_ALL=C\numask 077\nulimit -c 0\n'+script)
    proc=subprocess.run(transport()+[cmd],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=140)
    require(not proc.returncode,'DEVICE_'+str(proc.returncode))
    return proc.stdout


def config():
    # Same four fields and order as Duo1 config(). Never expose values in logs.
    paths=[HOME/'xiaozhi_test.json',HOME/'xiaozhi_response.json']
    for path in paths:
        require(regular(path) and path.stat().st_mtime_ns<=REF.stat().st_mtime_ns,'SOURCE_CHANGED')
    test=json.loads(paths[0].read_text())
    ws=json.loads(paths[1].read_text())['websocket']
    obj=dict(url=ws['url'], token=ws['token'], mac=test['mac'], uuid=test['uuid'])
    url=urlsplit(obj['url'])
    data=json.dumps(obj).encode()
    require(all(isinstance(v,str) and v for v in obj.values()) and len(data)<=8192 and
            url.scheme=='wss' and url.hostname and url.username is None and url.password is None,'CONFIG')
    return data


# Only the owner's exact run and fixed non-secret filenames are inspected.
LIVE=r"""
[ "$(cat /system/vendor/quasar/version_full)" = '@FW@' ] || exit 31
lock=/dev/shm/jacob-independent-capture.lock
b=/dev/shm/jacob-ram.$run
v=$b/kit
d=$b/work
for x in "$b" "$v" "$d" "$lock"; do [ -d "$x" ] && [ ! -L "$x" ] || exit 32; done
[ "$(cat "$lock/owner")" = "$run" ] && [ "$(cat "$b/release")" = "$rel" ] || exit 33
[ ! -e "$d/stop" ] && [ ! -e "$d/end" ] && [ -f "$d/pulse" ] || exit 34
[ "$(readlink "$d/pcm-output-armhf")" = "$v/pcm-output-armhf" ] || exit 35
pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null || exit 36
live() {
 found=0
 for pid in $(pidof agent 2>/dev/null || :); do
  exe=$(readlink "/proc/$pid/exe" 2>/dev/null || :)
  case "$exe" in /dev/shm/jacob-ram.*/kit/agent*) ;; *) continue;; esac
  [ "$exe" = "$v/agent" ] || exit 37
  pid_match=$pid; found=$((found+1))
  [ "$(tr '\000' '\n' < "/proc/$pid/cmdline")" = "$(printf '%s\n' "$v/agent" duo "$d" "$run" "$rel")" ] || exit 38
  parent=$(awk '$1=="PPid:" {print $2}' "/proc/$pid/status")
  [ "$(tr '\000' '\n' < "/proc/$parent/cmdline" | tail -n 4)" = "$(printf '%s\n' "$v/house.sh" run "$rel" "$run")" ] || exit 39
  [ "$(readlink "/proc/$parent/cwd")" = "$v" ] || exit 40
 done
 [ "$found" = 1 ] || exit 41
}
live
"""
PROBE=r"""
cd "$v"
@VERIFY@
[ "$(sha256sum "/proc/$pid_match/exe" | cut -d ' ' -f1)" = '@AGENT@' ] || exit 43
live
[ "$first" = "$pid_match" ] || exit 44
for t in gzip sha256sum sh setsid nohup awk cat pidof ln cut wc sleep date grep tr readlink tail; do
 command -v "$t" >/dev/null || exit 45
done
[ -r /etc/ssl/certs/ca-certificates.crt ] && [ -r /system/vendor/quasar/quasar.cfg ] &&
 [ -r /sys/class/gpio/gpio414/value ] && [ -r /proc/asound/card0/pcm0p/sub0/status ] || exit 46
awk '$2=="/" {m=$4;f=$3} END {print "ROOT=" (m ~ /(^|,)rw(,|$)/?"RW":"RO"),(f=="ubifs"?"UBIFS":"OTHER")}' /proc/mounts
df -k / | awk 'END {print "FREE_KIB=" $(NF-2)}'
if [ -e /jacob-duo1 ] || [ -L /jacob-duo1 ]; then echo DEST=EXISTS; else echo DEST=NEW; fi
if [ -e /etc/init.d/S99zzjacob ] || [ -L /etc/init.d/S99zzjacob ]; then echo HOOK=TAKEN; else echo HOOK=ABSENT; fi
if grep -Eq '^[[:space:]]*[^#[:space:]].*/etc/init.d/S(\?\?|\[0-9\]\[0-9\])?\*' /etc/init.d/rcS; then echo RCS=PATTERN; else echo RCS=UNKNOWN; fi
echo LIVE=DUO1
"""


def live(run):
    require(re.fullmatch('[a-f0-9]{24}',run),'RUN')
    return 'run='+run+'\nrel='+RELEASE+'\n'+LIVE.replace('@FW@',FW)


def probe(run):
    checks='\n'.join(f'[ -f {name} ] && [ ! -L {name} ] && [ "$(wc -c < {name})" -eq {n} ] && '
                     f'[ "$(sha256sum {name} | cut -d " " -f1)" = {pin} ] || exit 42'
                     for name,(n,pin) in PINS.items())
    cmd=live(run)+'\nfirst=$pid_match\n'+PROBE.replace('@VERIFY@',checks).replace('@AGENT@',PINS['agent'][1])
    out=remote(cmd).decode('ascii').strip()
    require(re.fullmatch(r'ROOT=(RW|RO) (UBIFS|OTHER)\nFREE_KIB=[0-9]+\nDEST=(NEW|EXISTS)\nHOOK=(ABSENT|TAKEN)\nRCS=(PATTERN|UNKNOWN)\nLIVE=DUO1',out),'CHECK')
    return out


def phone(run):
    archive=HOME/'Jacob-Duo1-RAM.zip'
    require(KIT.resolve()==KIT,'KIT_PATH')
    if regular(KIT/'install.py'):
        source=(KIT/'install.py').read_bytes()
    else:
        require(regular(archive) and digest(archive.read_bytes())==ARCHIVE,'ZIP')
        with zipfile.ZipFile(archive) as z:
            source=z.read('__main__.py')
    require(digest(source)==SOURCE,'INSTALLER')
    if not KIT.exists():
        KIT.mkdir(mode=0o700,parents=True)
    require(KIT.is_dir() and KIT.stat().st_uid==os.getuid() and
            KIT.stat().st_mode & 0o077==0,'KIT_PATH')
    files={'install.py':source}
    for name,(n,pin) in PINS.items():
        path=KIT/name
        if not path.exists():
            files[name]=remote(live(run)+'\ncat "$v/'+name+'"')
        else:
            require(regular(path),'PHONE_FILE')
            files[name]=path.read_bytes()
        require(len(files[name])==n and digest(files[name])==pin,'PHONE_DIGEST')
    files['PHONE.sha256']=manifest(files)
    require(digest(files['PHONE.sha256'])==PHONE,'PHONE_INVENTORY')
    added=0
    for name,data in files.items():
        path=KIT/name
        if not path.exists():
            with path.open('xb') as f:
                os.fchmod(f.fileno(),0o400)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            added+=1
        require(regular(path) and stat.S_IMODE(path.stat().st_mode)==0o400 and path.read_bytes()==data,'READBACK')
    require(set(p.name for p in KIT.iterdir())==set(files),'EXTRA_FILES')
    print('PHONE=VERIFIED files=6 added='+str(added))
    return {name:files[name] for name in PINS}


def audit():
    os.umask(0o077)
    require(regular(REF) and REF.resolve()==REF,'REFERENCE')
    ref=json.loads(REF.read_bytes())
    require(ref['release']==RELEASE,'RELEASE')
    run=ref['run']
    report=probe(run)
    print(report)
    files=phone(run)
    private=config()
    print('CONFIG=LOCAL_SOURCE_UNCHANGED_BY_TIME')
    print('GZIP_KIB='+str(sum((len(gzip.compress(v,9,mtime=0))+4095)//4096*4 for v in files.values())))
    return run,report,files,private


def guarded(func):
    try:
        func()
    except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.SubprocessError,zipfile.BadZipFile):
        sys.exit('KEEP_STOP=LOCAL_OR_LINK')


if __name__=='__main__':
    guarded(audit)
