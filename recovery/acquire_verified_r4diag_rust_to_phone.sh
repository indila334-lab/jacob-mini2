#!/usr/bin/env bash
# G2 partial acquisition: retrieve ONLY the two SHA-pinned Rust ARM ELFs
# from historically published public releases, to a private phone folder.
# NO SSH, no Mini 2 writes, no execution of downloaded binaries.
set -euo pipefail
umask 077
[[ "$#" -eq 1 && "$1" == "--fetch-to-phone" ]] || {
  echo "usage: bash acquire_verified_r4diag_rust_to_phone.sh --fetch-to-phone" >&2
  exit 2
}
: "${HOME:?Termux HOME is required}"
command -v curl >/dev/null
command -v sha256sum >/dev/null
command -v mktemp >/dev/null
dest="$HOME/jacob-recovery-r4diag"
[ ! -L "$dest" ] || { echo "G2_ERROR=symlink_directory"; exit 1; }
mkdir -p "$dest"
[ -d "$dest" ] && [ ! -L "$dest" ] || { echo "G2_ERROR=bad_directory"; exit 1; }
chmod 700 "$dest"
base="https://github.com/indila334-lab/jacob-mini2/releases/download"

acquire() {
  local name="$1" tag="$2" expected="$3"
  local output="$dest/$name" part="" digest=""
  if [ -e "$output" ] || [ -L "$output" ]; then
    [ -f "$output" ] && [ ! -L "$output" ] || {
      echo "G2_ERROR=existing_not_regular_$name"; return 1;
    }
    digest=$(sha256sum "$output" | cut -d ' ' -f 1)
    [ "$digest" = "$expected" ] || {
      echo "G2_ERROR=existing_hash_mismatch_$name"; return 1;
    }
    echo "G2_ALREADY_VERIFIED=$name"
    return 0
  fi
  part=$(mktemp "$dest/.partial.$name.XXXXXXXX") || return 1
  if ! curl --fail --location --silent --show-error \
    --proto '=https' --proto-redir '=https' --retry 2 --max-time 120 \
    "$base/$tag/$name" --output "$part"; then
    rm -f "$part"
    echo "G2_ERROR=release_download_$name"
    return 1
  fi
  digest=$(sha256sum "$part" | cut -d ' ' -f 1)
  if [ "$digest" != "$expected" ]; then
    rm -f "$part"
    echo "G2_ERROR=download_hash_mismatch_$name"
    return 1
  fi
  chmod 600 "$part"
  if [ -e "$output" ] || [ -L "$output" ]; then
    rm -f "$part"
    echo "G2_ERROR=destination_appeared_$name"
    return 1
  fi
  mv "$part" "$output"
  echo "G2_VERIFIED=$name SHA256=$digest"
}

acquire "jacob_stream_capture" "v2-firstmic-sixlanes-diag-20261211" \
  "b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c"
acquire "jacob_followup_capture" "v2-followup-no-local-gate-20261211" \
  "76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6"
echo "G2_RUST_ONLY_OK"
echo "G2_GO_PLAYER_CONTROLLER_GUARDIAN_NOT_YET_VERIFIED"
