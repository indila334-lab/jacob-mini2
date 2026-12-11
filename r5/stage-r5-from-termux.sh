#!/data/data/com.termux/files/usr/bin/bash
# STAGE ONLY: 4 verified R5 binaries, controller and guardian in NEW paths.
# No R3/R4 writes, credentials, stock service changes or voice recording.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo R5_STAGE_USAGE=stage-only; exit 2; }
fail(){ echo "R5_STAGE_ERROR=$1"; exit 1; }
home="$HOME/jacob-r4diag"
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail unexpected_stage
[ -f "$home/r4diag-phone.sh" ] && [ ! -L "$home/r4diag-phone.sh" ] || fail R4diag_runner_missing
first=b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c
follow=76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6
oldgo=87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a
newgo=8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716
compressedsha=0f21d5295ae1f488f1acab8818959bf774bcb2cded7597401de00a7b2e9de388
controllerblob=5295a48ef6fd55948bc7d0f7f680783aeb5a1abb
guardianblob=f9f6afad15568df5f95238d6f00bfc816274a8c9
r5tmp="$stage/.r5-stage-once-20261211"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# GitHub Actions returned REAL HTTP 403 while publishing a Release.
# The same CI-green ARM ELF is available as 17 public, immutable Git blobs.
# Concatenate verified gzip bytes and verify BOTH compressed and ELF SHA.
command -v gzip >/dev/null || fail local_gzip_missing
: > "$work/go.gz"
for ((i=0;i<17;i++)); do
 part=$(printf '%03d' "$i")
 curl -fLsS --retry 2 --max-time 50 \
  "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/8cc27466a09324403c79e4316777e2ad09097e71/r5/binaries/20261211-ready/go.gz.part$part" \
  -o "$work/part-$part" || fail "public_arm_part_download_failed_$part"
 [ -s "$work/part-$part" ] || fail "public_arm_part_empty_$part"
 cat "$work/part-$part" >> "$work/go.gz" || fail "public_arm_part_concat_failed_$part"
done
[ "$(sha256sum "$work/go.gz" | cut -d ' ' -f 1)" = "$compressedsha" ] || fail public_arm_gzip_sha_mismatch
gzip -dc "$work/go.gz" > "$work/go" || fail public_arm_gzip_decode_failed
[ "$(sha256sum "$work/go" | cut -d ' ' -f 1)" = "$newgo" ] || fail public_arm_elf_sha_mismatch
echo R5_STAGE_PUBLIC_BINARY_PARTS_SHA_VERIFIED=yes
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/bb5c2820db8fc3053e170e247408f48ccf65cb90/r5/v2-dialogue-trial-r5.sh" \
 -o "$work/controller" || fail controller_download
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/a64026471e46f84ad928fc99118e4ee7612b9448/r5/v2-guardian-signal-r5.sh" \
 -o "$work/guardian" || fail guardian_download
[ "$(git hash-object "$work/controller")" = "$controllerblob" ] || fail controller_source_mismatch
[ "$(git hash-object "$work/guardian")" = "$guardianblob" ] || fail guardian_source_mismatch
sh -n "$work/controller" && sh -n "$work/guardian" || fail shell_syntax
echo R5_STAGE_PUBLIC_SOURCE_AND_ARM_SHA_VERIFIED=yes
bash "$home/r4diag-phone.sh" --verify || fail R4diag_prior_verify
remote "sh -s -- '$stage' '$first' '$follow' '$oldgo'" <<'REMOTE_PREFLIGHT' || fail R4diag_physical_baseline_does_not_match
set -eu
d=$1; a=$2; b=$3; c=$4
src="$d/v2-binaries-r4diag"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
[ -d "$src" ] && [ ! -L "$src" ]
pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null
[ "$(sha "$src/jacob_stream_capture")" = "$a" ]
[ "$(sha "$src/jacob_followup_capture")" = "$b" ]
[ "$(sha "$src/jacob-auto-connector-arm")" = "$c" ]
[ -x "$src/pcm-output-armhf" ] && [ ! -L "$src/pcm-output-armhf" ]
for p in "$d/v2-binaries-r5" "$d/v2-dialogue-trial-r5.sh" "$d/v2-guardian-signal-r5.sh" "$d/.r5-stage-once-20261211";do
 [ ! -e "$p" ] && [ ! -L "$p" ] || exit 1
done
echo R5_STAGE_VERIFIED_BASELINE_R4DIAG=yes
REMOTE_PREFLIGHT

remote "umask 077; mkdir '$r5tmp'" || fail prep_namespace_create
cleanup_remote(){
 # This path was absent at preflight. Remove ONLY files created by this run.
 remote "sh -s -- '$r5tmp'" <<'REMOTE_CLEAN' || true
set +e
d=$1
case "$d" in /dev/shm/jacob-frontend.*/.r5-stage-once-20261211) ;; *) exit 2;; esac
for f in jacob_stream_capture jacob_followup_capture pcm-output-armhf jacob-auto-connector-arm controller guardian;do rm -f "$d/$f";done
rmdir "$d" 2>/dev/null
REMOTE_CLEAN
}
committed=no
finish(){
 if [ "$committed" = no ];then cleanup_remote;fi
 rm -rf "$work"
}
trap finish EXIT
remote "sh -s -- '$stage' '$r5tmp' '$first' '$follow'" <<'REMOTE_COPY' || fail copy_verified_R4diag_audio
set -eu
d=$1; target=$2; a=$3; b=$4; src="$d/v2-binaries-r4diag"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
[ "$(sha "$src/jacob_stream_capture")" = "$a" ]
[ "$(sha "$src/jacob_followup_capture")" = "$b" ]
for f in jacob_stream_capture jacob_followup_capture pcm-output-armhf;do
 [ -x "$src/$f" ] && [ ! -L "$src/$f" ] || exit 1
 cp -p "$src/$f" "$target/$f"
 [ "$(sha "$src/$f")" = "$(sha "$target/$f")" ] || exit 1
done
REMOTE_COPY
send(){
 file=$1; dest=$2; sha=$3
 remote "umask 077; cat > '$r5tmp/$dest' && [ \"\$(sha256sum '$r5tmp/$dest' | cut -d ' ' -f 1)\" = '$sha' ] && chmod 700 '$r5tmp/$dest'" < "$work/$file" || fail "remote_write_$dest"
}
send go jacob-auto-connector-arm "$newgo"
sha_controller=$(sha256sum "$work/controller" | cut -d ' ' -f 1)
sha_guardian=$(sha256sum "$work/guardian" | cut -d ' ' -f 1)
send controller controller "$sha_controller"
send guardian guardian "$sha_guardian"
remote "sh -s -- '$stage' '$r5tmp' '$first' '$follow' '$oldgo' '$newgo' '$sha_controller' '$sha_guardian'" <<'REMOTE_COMMIT' || fail remote_transaction_failed
set -eu
d=$1; tmp=$2; a=$3; b=$4; c=$5; new=$6; controller=$7; guardian=$8
src="$d/v2-binaries-r4diag"
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null
[ "$(sha "$src/jacob_stream_capture")" = "$a" ]
[ "$(sha "$src/jacob_followup_capture")" = "$b" ]
[ "$(sha "$src/jacob-auto-connector-arm")" = "$c" ]
[ "$(sha "$tmp/jacob_stream_capture")" = "$a" ]
[ "$(sha "$tmp/jacob_followup_capture")" = "$b" ]
[ "$(sha "$tmp/jacob-auto-connector-arm")" = "$new" ]
[ "$(sha "$tmp/pcm-output-armhf")" = "$(sha "$src/pcm-output-armhf")" ]
[ "$(sha "$tmp/controller")" = "$controller" ]
[ "$(sha "$tmp/guardian")" = "$guardian" ]
sh -n "$tmp/controller" && sh -n "$tmp/guardian"
[ ! -e "$d/v2-binaries-r5" ] && [ ! -e "$d/v2-dialogue-trial-r5.sh" ] && [ ! -e "$d/v2-guardian-signal-r5.sh" ]
mv "$tmp" "$d/v2-binaries-r5"
mv "$d/v2-binaries-r5/controller" "$d/v2-dialogue-trial-r5.sh"
mv "$d/v2-binaries-r5/guardian" "$d/v2-guardian-signal-r5.sh"
[ "$(sha "$d/v2-binaries-r5/jacob-auto-connector-arm")" = "$new" ]
pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null
echo R5_STAGE_INDEPENDENT_NAMESPACE_INSTALLED=yes
echo R5_STAGE_STOCK_AND_R4_UNCHANGED=yes
REMOTE_COMMIT
committed=yes
bash "$home/r4diag-phone.sh" --verify || fail R4diag_post_verify
echo R5_STAGE_READY_SEPARATE_LIVE=yes
echo R5_STAGE_NO_VOICE_RUN=yes
