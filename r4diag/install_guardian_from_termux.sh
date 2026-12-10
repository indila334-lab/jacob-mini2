#!/data/data/com.termux/files/usr/bin/bash
# R4diag-only follow-up: atomically upgrade the staged signal-only watcher
# to a bounded independent Alice restarter. No trial launch or stock stop.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--prepare-guardian" ] || {
 echo 'usage: bash install_guardian_from_termux.sh --prepare-guardian'; exit 2;
}
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || exit 2
oldguardian="$HOME/leon-lab/experiments/alice-mini2/jacob-independent/v2-guardian-signal.sh"
phone="$HOME/jacob-r4diag/r4diag-phone.sh"
guardian="$stage/v2-guardian-r4diag.sh"
backup="$stage/v2-guardian-r4diag.signal-only.backup"
trial="$stage/v2-dialogue-trial-r4diag"
new_expected_blob=bedb1180097517b83acbf787c86f813a779cb356
src_url='https://raw.githubusercontent.com/indila334-lab/jacob-mini2/3db269bc725602845d8ee81f4c00411e8537b132/r4diag/guardian-auto-restore.sh'
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
     -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
fail(){ echo "R4DIAG_GUARD_ERROR=$1"; exit 1; }
[ -f "$oldguardian" ] && [ ! -L "$oldguardian" ] && sh -n "$oldguardian" || fail missing_old_guard
[ -f "$phone" ] && [ ! -L "$phone" ] || fail missing_r4diag_phone_pack
command -v curl >/dev/null && command -v git >/dev/null || fail curl_or_git_missing
bash "$phone" --verify || fail previous_r4diag_not_verified
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
sed 's|/v2-dialogue-trial-r4)|/v2-dialogue-trial-r4diag)|' "$oldguardian" > "$dir/old.sh"
sh -n "$dir/old.sh"
oldsha=$(sha256sum "$dir/old.sh" | cut -d ' ' -f 1)
curl --fail --location --silent --show-error --retry 2 --max-time 35 \
  "$src_url" -o "$dir/new.sh" || fail guardian_download
[ "$(git hash-object "$dir/new.sh")" = "$new_expected_blob" ] || fail guardian_source_sha
sh -n "$dir/new.sh" || fail guardian_syntax
newsha=$(sha256sum "$dir/new.sh" | cut -d ' ' -f 1)
remote "set -eu;
  [ ! -e '$trial' ] && [ ! -L '$trial' ] &&
  [ -f '$guardian' ] && [ ! -L '$guardian' ] &&
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null &&
  [ -f '/system/vendor/quasar/.leon-voice-stock.cfg' ] &&
  cmp -s /system/vendor/quasar/quasar.cfg /system/vendor/quasar/.leon-voice-stock.cfg" \
  || fail remote_not_pristine
existing=$(remote "sha256sum '$guardian' | cut -d ' ' -f 1") || fail remote_guard_hash
if [ "$existing" = "$newsha" ]; then
  echo R4DIAG_GUARD_ALREADY_UPGRADED
elif [ "$existing" = "$oldsha" ]; then
  remote "set -eu; [ ! -e '$backup' ] && [ ! -L '$backup' ];
    cp -p '$guardian' '$backup';
    test \"\$(sha256sum '$backup' | cut -d ' ' -f 1)\" = '$oldsha'" \
    || fail cannot_preserve_old_guard
  remote "set -eu; umask 077;
    [ ! -e '$guardian.auto.new' ] && [ ! -L '$guardian.auto.new' ];
    trap 'rm -f \"$guardian.auto.new\"' EXIT;
    cat > '$guardian.auto.new';
    [ \"\$(sha256sum '$guardian.auto.new' | cut -d ' ' -f 1)\" = '$newsha' ];
    sh -n '$guardian.auto.new';
    chmod 700 '$guardian.auto.new';
    mv '$guardian.auto.new' '$guardian'" < "$dir/new.sh" || fail remote_guard_install
else
  fail unexpected_existing_guard
fi
remote "set -eu;
  [ ! -e '$trial' ] &&
  [ -f '$guardian' ] && [ ! -L '$guardian' ] &&
  [ \"\$(sha256sum '$guardian' | cut -d ' ' -f 1)\" = '$newsha' ] &&
  sh -n '$guardian' &&
  grep -Fq 'GUARDIAN_STOCK_RESTORED=confirmed' '$guardian' &&
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null" \
  || fail postcheck
echo R4DIAG_AUTONOMOUS_GUARD_READY_STOCK_UNTOUCHED
