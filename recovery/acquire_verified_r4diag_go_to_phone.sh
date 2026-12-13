#!/usr/bin/env bash
# G2 phone-only acquisition of EXACT numeric first-input R4diag ARM Go
# from published 2026-12-11 Release, previously physically pinned in two-turn success.
# No SSH, no MinI2 writes, no program execution, no secret/config printing.
set -euo pipefail
umask 077
[[ "$#" -eq 1 && "$1" == "--fetch-to-phone" ]] || {
  echo "usage: bash acquire_verified_r4diag_go_to_phone.sh --fetch-to-phone" >&2
  exit 2
}
: "${HOME:?Termux HOME required}"
command -v curl >/dev/null
command -v sha256sum >/dev/null
command -v mktemp >/dev/null
dest="$HOME/jacob-recovery-r4diag"
[ ! -L "$dest" ] || { echo "G2_GO_ERROR=symlink_dest"; exit 1; }
mkdir -p "$dest"
[ -d "$dest" ] && [ ! -L "$dest" ] || { echo "G2_GO_ERROR=bad_dest"; exit 1; }
chmod 700 "$dest"
output="$dest/jacob-auto-connector-arm"
expected=87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a
url="https://github.com/indila334-lab/jacob-mini2/releases/download/v2-dialogue-connector-firstinput-numeric-20261211/jacob-auto-connector-arm"

if [ -e "$output" ] || [ -L "$output" ]; then
  [ -f "$output" ] && [ ! -L "$output" ] || {
    echo "G2_GO_ERROR=existing_not_regular"; exit 1;
  }
  actual=$(sha256sum "$output" | cut -d ' ' -f1)
  [ "$actual" = "$expected" ] || {
    echo "G2_GO_ERROR=existing_hash_mismatch"; exit 1;
  }
  echo "G2_GO_ALREADY_VERIFIED_SHA256=$actual"
else
  part=$(mktemp "$dest/.partial.go.XXXXXXXX")
  trap 'rm -f "$part"' EXIT
  curl --fail --location --silent --show-error --retry 2 --max-time 120 \
    --proto '=https' --proto-redir '=https' "$url" --output "$part" || {
      echo "G2_GO_ERROR=release_download"; exit 1;
    }
  actual=$(sha256sum "$part" | cut -d ' ' -f1)
  [ "$actual" = "$expected" ] || {
    echo "G2_GO_ERROR=download_hash_mismatch"; exit 1;
  }
  [ ! -e "$output" ] && [ ! -L "$output" ] || {
    echo "G2_GO_ERROR=destination_appeared"; exit 1;
  }
  chmod 600 "$part"
  mv "$part" "$output"
  trap - EXIT
  echo "G2_GO_VERIFIED_SHA256=$actual"
fi
echo G2_R4DIAG_GO_ONLY_OK
echo G2_PLAYER_CONTROLLER_GUARDIAN_NOT_YET_VERIFIED
