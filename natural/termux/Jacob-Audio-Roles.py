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
    return ['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oIdentitiesOnly=yes',
            '-oConnectTimeout=8','-i',str(key),'-p','2222','root@'+str(ip),'sh -c '+shlex.quote(PROBE)]


def clean(raw):
    lines = raw.decode('ascii').splitlines()
    required = {'maind','quasar_launcher2','begemot','q_matter','q_zigbee','q_iot','task_matter','lock','pcm_c','pcm_p'}
    if not all(LINE.fullmatch(line) for line in lines) or {line.split('=')[0] for line in lines}!=required:
        raise ValueError
    return '\n'.join(sorted(set(lines)))


def main():
    try:
        result = subprocess.run(connection(Path.home()),stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,check=True)
        print('AUDIO_ROLES · только чтение')
        print(clean(result.stdout))
        print('Службы не останавливались. Записи звука и команд света не было.')
    except (OSError, ValueError, EOFError, subprocess.SubprocessError):
        sys.exit('Не удалось проверить роли звука. Службы и настройки не менялись.')


if __name__=='__main__':
    main()
