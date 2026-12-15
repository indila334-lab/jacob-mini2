#!/usr/bin/env bash
# Host Linux x86_64. Run from a fresh output directory, never in the R5 archive.
set -euo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?output directory required}
mkdir -p "$out"
out=$(cd "$out" && pwd)
command -v go rustc cargo zig >/dev/null
test "$(go env GOVERSION)" = go1.27.5
test "$(zig version)" = 0.14.1
rustc --version | grep -q '^rustc 1\.99\.1 '
src="$out/source"
if [ ! -d "$src" ]; then
 if [ -e "$here/upstream/satellite/Cargo.toml" ]; then
  cp -R "$here/upstream" "$src"
 else
  bash "$here/../followup/materialize-source.sh" "$src"
 fi
fi
cd "$src"
# Verify the pinned Pulsar tree on first build and on reuse.
while read -r hash path; do
 test "$(git hash-object "$path")" = "$hash"
done < "$here/../followup/UPSTREAM_BLOBS.txt"
python3 - "$here/Cargo.lock" <<'PY'
import sys,tomllib
def external(path):
 with open(path,'rb') as f:
  return {(p['name'],p['version'],p.get('source'),p.get('checksum')) for p in tomllib.load(f)['package'] if 'source' in p}
if not external(sys.argv[1]) <= external('satellite/Cargo.lock'):
 raise SystemExit('Pulsar dependency mismatch')
PY
work="$out/audio"
mkdir -p "$work"
cp -R satellite/crates "$work/"
cp satellite/Cargo.toml "$here/Cargo.lock" "$work/"
python3 "$here/add_drain.py" "$work"
cp "$here/cue.rs" "$work/crates/pulsar-audio/src/jacob_cue.rs"
cp "$here/capture.rs" "$work/crates/pulsar-audio/src/bin/jacob_natural.rs"
cat > "$out/armcc" <<'LINKER'
#!/bin/sh
exec zig cc -target arm-linux-gnueabihf.2.23 -mcpu=cortex_a7 "$@"
LINKER
chmod 700 "$out/armcc"
export CARGO_TARGET_ARMV7_UNKNOWN_LINUX_GNUEABIHF_LINKER="$out/armcc"
export CARGO_PROFILE_RELEASE_STRIP=symbols
cd "$work"
cargo build --locked --release --target armv7-unknown-linux-gnueabihf -p pulsar-audio --bin jacob_natural
cp "${CARGO_TARGET_DIR:-$work/target}/armv7-unknown-linux-gnueabihf/release/jacob_natural" "$out/capture"
cd "$here"
go mod verify
CGO_ENABLED=0 GOOS=linux GOARCH=arm GOARM=7 go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w -buildid=" -o "$out/agent" .
python3 bundle.py "$out/agent" "$out/capture" "$out/Jacob-Natural.py"
cd "$out"
sha256sum agent capture Jacob-Natural.py > SHA256SUMS
