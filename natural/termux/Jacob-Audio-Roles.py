#!/usr/bin/env python3
"""Read only the stock audio owners and service markers. No config or audio."""
import ipaddress
from pathlib import Path
import re
import shlex
import subprocess
import sys

# Return fixed categories only. Never read user audio, credentials, environment,
# command lines, process memory or configuration. Never execute the init script.
PROBE = r'''
export LC_ALL=C
root=/system/vendor/quasar
for name in maind quasar_launcher2 begemot; do
 if pidof "$name" >/dev/null 2>&1; then echo "$name=up"; else echo "$name=absent"; fi
done
q="$root/q"
for key in matter zigbee iot; do
 if [ ! -r "$q" ]; then flag=unknown
 elif grep -iq "$key" "$q"; then flag=mentioned
 else flag=not_seen; fi
 echo "q_$key=$flag"
done
# Only expose a coarse marker, never any raw process name or number.
seen=not_seen
for f in /proc/[0-9]*/comm; do
 [ -r "$f" ] || continue
 IFS= read -r label < "$f" || continue
 case "$label" in *matter*|*Matter*|*MATTER*) seen=mentioned; break;; esac
done
echo "task_matter=$seen"
if [ -d /dev/shm/jacob-independent-capture.lock ]; then echo lock=present; else echo lock=absent; fi
for side in c p; do
 found=no
 for f in /proc/asound/card*/pcm*"$side"/sub*/status; do
  [ -r "$f" ] || continue
  found=yes
  if grep -q '^closed' "$f"; then echo "pcm_$side=closed"; continue; fi
  id=$(awk '$1=="owner_pid" && $3 ~ /^[0-9]+$/ {print $3;exit}' "$f")
  case "$id" in ''|*[!0-9]*) who=unknown;;
   *) cmd=$(cat "/proc/$id/comm" 2>/dev/null)
    case "$cmd" in maind|begemot|quasar_launcher*) who=$cmd;;
     '') who=unknown;; *) who=other;; esac;;
  esac
  case "$who" in quasar_launcher*) who=launcher;; esac
  echo "pcm_$side=$who"
 done
 if [ "$found" = no ]; then echo "pcm_$side=unknown"; fi
done
'''

LINE = re.compile(r'(?:maind|quasar_launcher2|begemot)=(?:up|absent)|'
                  r'q_(?:matter|zigbee|iot)=(?:mentioned|not_seen|unknown)|'
                  r'task_matter=(?:mentioned|not_seen)|lock=(?:present|absent)|pcm_[cp]=(?:maind|begemot|launcher|other|unknown|closed)')



# ALSA's owner_pid may be the opening thread. Cross-check its group with
# the processes holding the capture node. Only stat the node, never open it.
OWNER = r'''
export LC_ALL=C
role() {
 label=
 IFS= read -r label < "/proc/$1/comm" || :
 case "$label" in
  maind) echo maind;;
  quasar_launcher*) echo launcher;;
  begemot) echo begemot;;
  pulseaudio|pipewire|audioserver|audio_server) echo audio;;
  *)
   exe=$(readlink "/proc/$1/exe" 2>/dev/null)
   case "$exe" in
    */maind) echo maind;;
    */quasar_launcher*) echo launcher;;
    */begemot) echo begemot;;
    /system/vendor/quasar/*) echo quasar;;
    '') if [ -n "$label" ]; then echo other; else echo unknown; fi;;
    *) echo other;;
   esac;;
 esac
}
holders=
for node in /dev/snd/pcmC*D*c; do
 [ -e "$node" ] || continue
 for dir in /proc/[0-9]*/fd; do
  for handle in "$dir"/[0-9]*; do
   [ "$handle" -ef "$node" ] 2>/dev/null || continue
   pid=${dir%/fd}; pid=${pid##*/}
   holders="$holders $pid "
   echo "holder=$(role "$pid")"
   break
  done
 done
done
[ -n "$holders" ] || echo holder=not_seen
found=no
for f in /proc/asound/card*/pcm*c/sub*/status; do
 [ -r "$f" ] || continue
 found=yes
 tid=$(awk '$1=="owner_pid" && $3 ~ /^[0-9]+$/ {print $3;exit}' "$f")
 leader=
 case "$tid" in
  ''|*[!0-9]*) ;;
  *) leader=$(awk '$1=="Tgid:" && $2 ~ /^[0-9]+$/ {print $2;exit}' "/proc/$tid/status" 2>/dev/null);;
 esac
 if [ -z "$leader" ]; then
  if grep -q '^closed' "$f"; then echo capture=closed; else echo capture=unknown; fi
  continue
 fi
 kind=thread
 [ "$tid" != "$leader" ] || kind=leader
 match=not_seen
 case "$holders" in *" $leader "*) match=held;; esac
 echo "capture=$(role "$leader")/$kind/$match"
done
[ "$found" = yes ] || echo capture=unknown
matter=no
iot=no
for f in /proc/[0-9]*/task/[0-9]*/comm; do
 [ -r "$f" ] || continue
 IFS= read -r name < "$f" || continue
 case "$name" in
  *[Mm][Aa][Tt][Tt][Ee][Rr]*|*CHIPStack*|*CHIPEvent*) key=matter; matter=yes;;
  *[Ii][Oo][Tt]*|*SmartHome*|*Smarthome*) key=iot; iot=yes;;
  *) continue;;
 esac
 pid=${f%/task/*}; pid=${pid##*/}
 same=not_seen
 case "$holders" in *" $pid "*) same=held;; esac
 echo "$key=$(role "$pid")/$same"
done
[ "$matter" = yes ] || echo matter=not_seen
[ "$iot" = yes ] || echo iot=not_seen
'''

ROLE = r'(?:maind|launcher|begemot|audio|quasar|other|unknown)'
OWNER_LINE = re.compile(
    rf'holder=(?:{ROLE}|not_seen)|capture=(?:closed|unknown|{ROLE}/(?:thread|leader)/(?:held|not_seen))|'
    rf'(?:iot|matter)=(?:not_seen|{ROLE}/(?:held|not_seen))'
)


def connection(home, owner=False):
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
    return ['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oIdentitiesOnly=yes',
            '-oConnectTimeout=8','-i',str(key),'-p','2222','root@'+str(ip),'sh -c '+shlex.quote(OWNER if owner else PROBE)]


def clean(raw, owner=False):
    lines = raw.decode('ascii').splitlines()
    required = {'maind','quasar_launcher2','begemot','q_matter','q_zigbee','q_iot','task_matter','lock','pcm_c','pcm_p'}
    if owner:
        required = {'capture','holder','iot','matter'}
    pattern = OWNER_LINE if owner else LINE
    if not all(pattern.fullmatch(line) for line in lines) or {line.split('=')[0] for line in lines}!=required:
        raise ValueError
    return '\n'.join(sorted(set(lines)))


def main():
    try:
        owner = sys.argv[1:] == ['--owner']
        result = subprocess.run(connection(Path.home(), owner),stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,check=True)
        report = clean(result.stdout, owner)
        print('AUDIO_OWNER' if owner else 'AUDIO_ROLES', '· только чтение')
        print(report)
        print('Службы не останавливались. Записи звука и команд света не было.')
    except (OSError, ValueError, EOFError, subprocess.SubprocessError):
        sys.exit('Не удалось проверить роли звука. Службы и настройки не менялись.')


if __name__=='__main__':
    main()
