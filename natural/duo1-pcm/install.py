"""Private Termux utility for the verified Duo1 PCM session. No trial/start calls."""
import os,sys,json,gzip,subprocess
import audit as a
import pins as p

BASE=r"""
base=/jacob-duo1
new=$base/pcm-v1
entry=/etc/init.d/S99zzjacob
boot=/proc/sys/kernel/random/boot_id
absent() { [ ! -e "$1" ] && [ ! -L "$1" ]; }
plain() { [ -f "$1" ] && [ ! -L "$1" ]; }
hash() { sha256sum "$1" | cut -d ' ' -f1; }
match() { plain "$1" && [ "$(hash "$1")" = "$2" ]; }
private() { [ -d "$1" ] && [ ! -L "$1" ] && [ "$(ls -ldn "$1" | awk '{print $1,$3}')" = 'drwx------ 0' ]; }
service() { match "$1" "$2" && [ "$(ls -ldn "$1" | awk '{print $1,$3}')" = '-rwx------ 0' ]; }
same() { plain "$1" && plain "$2" && [ "$1" -ef "$2" ]; }
space() { df -k / | awk 'END{print $(NF-2)}'; }
[ "$(id -u)" = 0 ] && [ "$(cat /system/vendor/quasar/version_full)" = '@FW@' ] || exit 50
private "$base" && [ "$(cd /etc/init.d && pwd -P)" = /etc/init.d ] || exit 51
select_current() {
 if same "$entry" "$base/duo-init" && service "$entry" @OSHA@; then
   selected=DUO1
 elif private "$new" && same "$entry" "$new/duo-init" && service "$entry" @NSHA@; then
   selected=PCM
 else exit 52; fi
 state=$(sh "$entry" status) || exit 53
 case "$state" in ENABLED|NEXT_BOOT|DISABLED|BLOCKED) ;; *) exit 53;; esac
}
select_current
report() {
 select_current
 echo "SELECTED=$selected BOOT=$state FREE_KIB=$(space)"
}
"""
PRE=r"""
awk '$2=="/" && $3=="ubifs" && $4 ~ /(^|,)rw(,|$)/ {ok=1} END{exit !ok}' /proc/mounts || exit 54
match /etc/init.d/rcS @RCS@ && [ -x /etc/init.d/rcS ] && [ -x /etc/init.d/S99quasar ] || exit 55
grep -Eq '^[0-9a-f-]{36}$' "$boot" || exit 56
absent "$base/DISABLED" && absent "$new/DISABLED" || exit 57
case "$state" in ENABLED|NEXT_BOOT) ;; *) exit 57;; esac
# The preserved runner only verifies and then returns 61 when its permission is on.
old_ok() {
 service "$base/duo-init" @OSHA@ && match "$base/restore.sh" @ORUN@ &&
 plain "$base/DISABLE_TESTED" && [ "$(sh "$base/duo-init" status)" = "$state_old" ]
}
state_old=$state
service "$base/duo-init" @OSHA@ || exit 58
state_old=$(sh "$base/duo-init" status) || exit 58
case "$state_old" in ENABLED|NEXT_BOOT) ;; *) exit 58;; esac
old_ok || exit 58
rc=0
sh "$base/restore.sh" check >/dev/null || rc=$?
[ "$rc" = 61 ] || exit 59
echo ORIGINAL=VERIFIED
"""
LIVE=r"""
identity() {
 live
 pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null || exit 60
 ticks=$(awk '{print $22}' "/proc/$pid_match/stat")
 [ -n "$ticks" ] || exit 61
 now=$pid_match.$ticks
}
identity
first=$now
[ "$(hash "/proc/$pid_match/exe")" = '@AGENT@' ] && match "$v/SHA256SUMS" @RELEASE@ || exit 62
(cd "$v" && sha256sum -c SHA256SUMS >/dev/null) || exit 62
match "$base/client.json" @CONFIG@ || exit 63
echo "LIVE=PCM FREE_KIB=$(space) NEED_KIB=$need"
"""
STAGE=r"""
if absent "$new"; then
 [ "$selected" = DUO1 ] && [ "$(space)" -ge "$need" ] || exit 64
 mkdir "$new" && private "$new" || exit 65
 cd "$new"
 tar -xf - || exit 66
 @NEWFILES@
 for file in client.json house.sh.gz pcm-output-armhf.gz; do
  ln "$base/$file" "$file" || exit 67
 done
 set -C
 sha256sum agent.gz SHA256SUMS.gz house.sh.gz pcm-output-armhf.gz client.json restore.sh > LOCAL.sha256
 chmod 400 LOCAL.sha256
 hash "$boot" > INSTALL_BOOT
 chmod 700 duo-init
 service duo-init @NSHA@ && sh -n duo-init && sh -n restore.sh || exit 68
 : > DISABLED
 echo @RELEASE@ > ENABLED
 [ "$(sh ./duo-init status)" = BLOCKED ] && [ "$(sh ./restore.sh check)" = CHECKED_DISABLED ] || exit 69
 mv DISABLED DISABLE_TESTED
 set +C
fi
private "$new" || exit 70
cd "$new"
service duo-init @NSHA@ && match restore.sh @NRUN@ && plain DISABLE_TESTED || exit 71
for file in client.json house.sh.gz pcm-output-armhf.gz; do same "$base/$file" "$file" || exit 72; done
target_state=$(sh ./duo-init status) || exit 73
case "$target_state" in NEXT_BOOT|ENABLED) ;; *) exit 73;; esac
rc=0
sh ./restore.sh check >/dev/null || rc=$?
[ "$rc" = 61 ] || exit 74
echo PCM=VERIFIED
identity
[ "$first" = "$now" ] || exit 75
[ "$(space)" -ge 2176 ] || exit 76
old_ok || exit 77
target=$new/duo-init
wanted=PCM
"""
SWITCH=r"""
before=$selected
select_current
[ "$before" = "$selected" ] || exit 78
if [ "$before" != "$wanted" ]; then
 prior=$base/duo-init
 if [ "$before" = PCM ]; then prior=$new/duo-init; fi
 # Both names remain inside the app. Rename changes only the registered Jacob entry.
 pending=$base/.pcm-switch
 absent "$pending" && ln "$target" "$pending" || exit 79
 same "$entry" "$prior" && same "$pending" "$target" &&
 absent "$base/DISABLED" && absent "$new/DISABLED" &&
 [ "$(sh "$pending" status)" = "$target_state" ] || exit 80
 recover() {
   if same "$entry" "$target" && absent "$pending"; then
    ln "$prior" "$pending" && mv -f "$pending" "$entry" || exit 88
   fi
 }
 trap 'recover' EXIT
 mv -f "$pending" "$entry" || exit 81
 select_current
 [ "$selected" = "$wanted" ] && [ "$state" = "$target_state" ] || exit 82
 @ENDCHECK@
 trap - EXIT
fi
report
"""
def expand(cmd):
    for name,value in dict(FW=a.FW,OSHA=p.OSHA,NSHA=a.digest(p.SERVICE),RCS=p.RCS,
                           ORUN=p.ORUN,NRUN=a.digest(p.RESTORE),AGENT=p.PINS['agent'][1],
                           RELEASE=p.RELEASE).items():
        cmd=cmd.replace('@'+name+'@',value)
    a.require('@' not in cmd,'TEMPLATE')
    return cmd

def plan(mode):
    cmd=BASE
    payload=b''
    if mode=='--status':
        cmd+='report\n'
    elif mode=='--disable':
        cmd+='''
if absent "$base/DISABLED"; then (set -C; : > "$base/DISABLED"); fi
plain "$base/DISABLED" && [ "$(sh "$entry" status)" = BLOCKED ] || exit 83
report
'''
    elif mode=='--rollback':
        cmd+=PRE+'''
target=$base/duo-init
target_state=$state_old
wanted=DUO1
'''+SWITCH.replace('@ENDCHECK@','old_ok || exit 84')
    elif mode=='--install':
        a.require(a.regular(a.REF) and a.REF.resolve()==a.REF,'PHONE_REF')
        ref=json.loads(a.REF.read_bytes())
        a.require(ref['release']==p.RELEASE,'PHONE_RELEASE')
        run=ref['run']
        a.require(a.KIT.resolve()==a.KIT,'PATH')
        files={}
        for name,(size,pin) in p.PINS.items():
            f=a.KIT/name
            a.require(a.regular(f) and f.stat().st_size==size,'PHONE_FILE')
            files[name]=f.read_bytes()
            a.require(a.digest(files[name])==pin,'PHONE_DIGEST')
        for name,pin in [('install.py',p.SOURCE),('PHONE.sha256',p.PHONE)]:
            f=a.KIT/name
            a.require(a.regular(f) and a.digest(f.read_bytes())==pin,'PHONE_INVENTORY')
        items={k+'.gz':gzip.compress(files[k],9,mtime=0) for k in ('agent','SHA256SUMS')}
        items.update({'restore.sh':p.RESTORE,'duo-init':p.SERVICE})
        need=sum((len(data)+4095)//4096*4 for data in items.values())+640+2048
        checks='\n '.join(f'match {n} {a.digest(data)} || exit 66' for n,data in items.items())
        payload=p.stream(items)
        cmd+=PRE+a.live(run)+f'\nneed={need}\n'+LIVE.replace('@CONFIG@',a.digest(a.config()))
        cmd+=STAGE.replace('@NEWFILES@',checks)
        cmd+=SWITCH.replace('@ENDCHECK@','identity\n [ "$first" = "$now" ] && old_ok && [ "$(space)" -ge 2048 ] || exit 85')
        cmd+='echo LIVE=SAME_PROCESS ALICE=UP\n'
    else:
        raise SystemExit('Use --install, --status, --rollback or --disable')
    return expand(cmd),payload

def main():
    os.umask(0o077)
    mode=sys.argv[1] if len(sys.argv)==2 else ''
    cmd,data=plan(mode)
    print('Duo1 PCM · '+mode+' · без запуска и перезагрузки',flush=True)
    full='sh -c '+a.shlex.quote('set -eu\nexport LC_ALL=C\numask 077\nulimit -c 0\n'+cmd)
    result=subprocess.run(a.transport()+[full],input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=200)
    receipt=False
    for line in result.stdout.decode('ascii','replace').splitlines():
        if a.re.fullmatch(r'(?:ORIGINAL=VERIFIED|PCM=VERIFIED|LIVE=PCM FREE_KIB=\d+ NEED_KIB=\d+|LIVE=SAME_PROCESS ALICE=UP|SELECTED=(?:PCM|DUO1) BOOT=(?:NEXT_BOOT|ENABLED|DISABLED|BLOCKED) FREE_KIB=\d+)',line):
            print(line)
            receipt |= line.startswith('SELECTED=')
    if result.returncode==64:
        raise SystemExit('KEEP_STOP=SPACE · места недостаточно, запись не начата.')
    a.require(result.returncode==0,'DEVICE_'+str(result.returncode))
    a.require(receipt,'STATUS')

if __name__=='__main__':
    a.guarded(main)
