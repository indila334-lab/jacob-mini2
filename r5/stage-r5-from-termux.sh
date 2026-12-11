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
newgo=59e9f83fcc77cafbe08aa34aa2709fe148e24a22812f621f375e668d7f2814dd
controllerblob=70dfa7709c610f80692428d94468fc59d64ef2e6
guardianblob=0ecd5312804af2f92845132afe04debacad269f9
r5tmp="$stage/.r5-stage-once-20261211"
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fLsS --retry 2 --max-time 60 \
 "https://github.com/indila334-lab/jacob-mini2/releases/download/v2-dialogue-connector-r5-multiturn-20261211/jacob-auto-connector-arm" \
 -o "$work/go" || fail Go_release_download
[ "$(sha256sum "$work/go" | cut -d ' ' -f 1)" = "$newgo" ] || fail Go_release_sha_mismatch
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/f3ad73e101fdc3872325c16140c763c80792e05f/r5/v2-dialogue-trial-r5.sh" \
 -o "$work/controller" || fail controller_download
curl -fLsS --retry 2 --max-time 40 \
 "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/7c5909c02fd18e3687f593f44dd26bedb2166867/r5/v2-guardian-signal-r5.sh" \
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
