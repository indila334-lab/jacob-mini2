#!/usr/bin/env bash
# Materialize the exact AGPL-3.0 Pulsar audio source subset, no device access.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target="${1:-$here/source}"
[[ ! -e "$target" ]] || { echo "Target already exists; choose an empty new path." >&2; exit 2; }
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git init -q "$tmp/upstream"
git -C "$tmp/upstream" fetch --no-tags --depth=1 https://github.com/Morvex885/pulsar.git 0deaa72f29b768f2b05c9b12e414e7c84062a4e1
[[ "$(git -C "$tmp/upstream" rev-parse FETCH_HEAD)" == "0deaa72f29b768f2b05c9b12e414e7c84062a4e1" ]]
mkdir "$tmp/selected"
while IFS= read -r line; do
  sha="${line%%  *}"
  path="${line#*  }"
  [[ "$sha" =~ ^[0-9a-f]{40}$ ]]
  case "$path" in
    LICENSE|satellite/Cargo.toml|satellite/Cargo.lock|satellite/rust-toolchain.toml|satellite/crates/pulsar-audio/*|satellite/crates/pulsar-alsa/*|satellite/crates/pulsar-core/*) ;;
    *) echo "Unexpected upstream path" >&2; exit 3 ;;
  esac
  [[ "$path" != *../* && "$path" != /* ]]
  mkdir -p "$tmp/selected/$(dirname "$path")"
  git -C "$tmp/upstream" show "FETCH_HEAD:$path" > "$tmp/selected/$path"
  [[ "$(git hash-object "$tmp/selected/$path")" == "$sha" ]]
done < "$here/UPSTREAM_BLOBS.txt"
mkdir -p "$(dirname "$target")"
mv "$tmp/selected" "$target"
printf 'PULSAR_AUDIO_SOURCE_VERIFIED=%s\n' "0deaa72f29b768f2b05c9b12e414e7c84062a4e1"
