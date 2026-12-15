#!/bin/sh
# A complete, independently addressable snapshot with shared immutable inodes.
# No agent credentials, logs or audio. Do not select or replace a previous baseline.
set -eu
umask 077
cd "${0%/*}"
. ./common.sh
setup_paths "$1" "$2"
verified && owned_lock && plain "$d/outcome.json" || fail archive_source
kind=$3
case "$kind" in
 trial)
  [ "$(cat "$d/go-exit")" = 0 ] && [ "$(cat "$d/restore")" = confirmed ] && stock_up && stock_config || fail archive_restore
  status='go=0 stock=confirmed'
  ;;
 serve)
  owner_alive "$d/agent.owner" && owner_alive "$d/guard" && stock_down || fail service_unverified
  status='go=running stock=not_requested'
  ;;
 *) fail kind;;
esac
mkdir -p "$base/saved"
out=$base/saved/$run
tmp=$base/saved/.new-$run
[ ! -e "$out" ] && [ ! -L "$out" ] || fail archive_collision
mkdir "$tmp"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
# Hard links survive deletion of the staging name and avoid another flash copy.
for f in SHA256SUMS $(awk '{print $2}' "$v/SHA256SUMS"); do
 ln "$v/$f" "$f" || exit 1
done
cp "$d/outcome.json" outcome.json
valid_outcome outcome.json "$run" "$release" || fail result
printf '%s\n' "mode=$kind $status" > verification
sha256sum * > .manifest
mv .manifest MANIFEST.sha256
while read -r hash file; do [ "$(sha "$file")" = "$hash" ] || fail archive_digest; done < MANIFEST.sha256
[ "$(sha SHA256SUMS)" = "$release" ] || fail archive_release
chmod 400 outcome.json verification MANIFEST.sha256
cd "$base/saved"
mv "$tmp" "$out"
trap - EXIT
chmod 500 "$out"
sync || fail archive_sync
sha "$out/MANIFEST.sha256" > "$d/archived"
