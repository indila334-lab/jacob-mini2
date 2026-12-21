#!/bin/sh
# Android Termux -> owner's own Mini 2 using existing trusted SSH.
# No GitHub secrets, SSH keys, firmware or system settings are modified.
set -eu
command -v curl >/dev/null 2>&1 || { echo "Install curl: pkg install curl"; exit 2; }
command -v ssh >/dev/null 2>&1 || { echo "Install openssh: pkg install openssh"; exit 2; }

addressfile="$HOME/jacob-r4diag/r4diag-phone.sh"
ip=''
if [ -r "$addressfile" ]; then
  ip=$(sed -n 's/^# Duo1 address only -p 2222 root@//p' "$addressfile" | head -n 1)
fi
if [ -z "$ip" ]; then
  printf 'Local IPv4 of your Mini 2 (from the router): '
  IFS= read -r ip
fi
case "$ip" in
  ''|*[!0-9.]*)
    echo "STARS_PHONE=INVALID_LOCAL_IP"
    exit 3
    ;;
esac
# Reject broadcast, multicast and obvious wrong addresses; owner supplies LAN IP.
case "$ip" in
  10.*|192.168.*|172.16.*|172.17.*|172.18.*|172.19.*|172.2?.*|172.30.*|172.31.*) ;;
  *) echo "STARS_PHONE=PRIVATE_LAN_IP_REQUIRED"; exit 3 ;;
esac
temp=$(mktemp "$HOME/mini2-stars.XXXXXX")
trap 'rm -f "$temp"' EXIT
trap 'exit 130' INT TERM
curl -fsSL 'https://raw.githubusercontent.com/indila334-lab/jacob-mini2/467e47cbdbbd5908173aa0b60f5e433ae0412ae2/tools/mini2-stars-temporary.sh' -o "$temp"
sh -n "$temp" || { echo "STARS_PHONE=INVALID_SCRIPT"; exit 4; }
echo "STARS_PHONE=SSH_CONNECT"
set -- -o BatchMode=yes -o StrictHostKeyChecking=yes -p 2222
if [ -r "$HOME/alice-mini2-phone" ]; then
  set -- "$@" -i "$HOME/alice-mini2-phone"
fi
ssh "$@" "root@$ip" 'sh -s' < "$temp"
