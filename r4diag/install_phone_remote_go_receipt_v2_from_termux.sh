#!/data/data/com.termux/files/usr/bin/bash
# Termux-only R4diag post-Go-replacement repair. NEVER touches the column's
# installed Go, controller, stock Alice or legacy R2/R3/R4.
# Single remote checksum expectation correction in the existing phone runner.
# Fetches a SHA-locked source-only Python patcher; backups+rolls back locally.
set -euo pipefail
umask 077
fail(){ echo "R4DIAG_GOPHONE_V2_ERROR=$1"; exit 1; }
[ "$#" -eq 1 ] && [ "$1" = "--repair-verify-only" ] || fail use_repair_verify_only
home="$HOME/jacob-r4diag"
phone="$home/r4diag-phone.sh"
backup="$phone.before-remote-go-receipt-v2-20261211"
[ -f "$phone" ] && [ ! -L "$phone" ] && [ -d "$home" ] && [ ! -L "$home" ] || fail missing_phone_runner
[ ! -e "$backup" ] && [ ! -L "$backup" ] || fail backup_collision
command -v curl >/dev/null && command -v git >/dev/null &&
  command -v python3 >/dev/null && command -v stat >/dev/null || fail local_tools_missing
tmp=$(mktemp -d "$home/.go-receipt-20261211.XXXXXXXX") || fail cannot_prepare_private_tmp
staged="$tmp/r4diag-phone.patched"
committed=no
patched=no
rollback(){
  rc=$?
  trap - EXIT
  if [ "$patched" = yes ] && [ "$committed" = no ]; then
    if [ -f "$backup" ] && [ ! -L "$backup" ]; then
      if cp -p "$backup" "$phone"; then
        echo R4DIAG_GOPHONE_V2_PHONE_RUNNER_ROLLED_BACK=yes
      else
        echo R4DIAG_GOPHONE_V2_CRITICAL_RESTORE_FROM_BACKUP_REQUIRED
      fi
    fi
  fi
  rm -rf "$tmp"
  exit "$rc"
}
trap rollback EXIT
curl -fLsS --retry 2 --max-time 60 \
  "https://raw.githubusercontent.com/indila334-lab/jacob-mini2/a5ed9a1fa1e8c67f9691b4efa4db2888382d32d5/r4diag/patch_phone_remote_go_receipt.py" \
  -o "$tmp/patch_phone.py" || fail patcher_download
[ "$(git hash-object "$tmp/patch_phone.py")" = "87dc4902288ff5cf6b6e55936d33fcf5313a5ada" ] || fail patcher_sha_mismatch
python3 -m py_compile "$tmp/patch_phone.py" || fail patcher_syntax
python3 "$tmp/patch_phone.py" "$phone" "$staged" || fail unexpected_phone_runner
bash -n "$staged" || fail updated_phone_syntax
before=$(sha256sum "$phone" | cut -d ' ' -f 1)
[ "$(sha256sum "$phone" | cut -d ' ' -f 1)" = "$before" ] || fail source_changed
chmod "$(stat -c '%a' "$phone")" "$staged" || fail preserve_phone_permissions
cp -p "$phone" "$backup" || fail cannot_backup_phone_runner
[ "$(sha256sum "$backup" | cut -d ' ' -f 1)" = "$before" ] || fail backup_mismatch
echo R4DIAG_GOPHONE_V2_BACKUP_PRESERVED
mv "$staged" "$phone" || fail cannot_install_phone_receipt
patched=yes
echo R4DIAG_GOPHONE_V2_UPDATED_REMOTE_GO_CHECK_ONLY
# The previous --verify failed only after a successful Go+controller swap.
# Run the original *read-only* verification procedure with the corrected
# installed Go digest. If ANY check fails, restore original phone script.
if ! bash "$phone" --verify; then
  fail phone_verify_failed_rolled_back
fi
echo R4DIAG_GOPHONE_V2_VERIFIED_REMOTE_AND_STOCK
committed=yes
echo R4DIAG_GOPHONE_V2_OLD_GO_FILE_UNTOUCHED
echo R4DIAG_GOPHONE_V2_GO_ON_COLUMN_UNTOUCHED
echo R4DIAG_GOPHONE_V2_R2_R3_R4_GUARDS_UNTOUCHED
echo R4DIAG_GOPHONE_V2_STAGED_READY_SEPARATE_LIVE
echo R4DIAG_GOPHONE_V2_NO_VOICE_RUN
