#!/data/data/com.termux/files/usr/bin/bash
# Prepare ONLY the corrected R4diag child fork on owner Mini 2.
# Existing failed trial and private credentials remain intact; NO --live.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ] || { echo "usage: --stage-only";exit 2; }
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || exit 2
ctl="$stage/v2-dialogue-trial-r4diag.sh"
ctl_old="$stage/v2-dialogue-trial-r4.sh"
trial="$stage/v2-dialogue-trial-r4diag"
guard="$stage/v2-guardian-r4diag.sh"
backup="$ctl.before-detached-target-fix.sh"
new="$ctl.detached-target.new"
patcher="$HOME/jacob-r4diag/fix_detached_target.py"
fail(){ echo "R4DIAG_CHILD_FIX_ERROR=$1";exit 1; }
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
[ -f "$patcher" ] && [ ! -L "$patcher" ] || fail missing_exact_patcher
command -v python3 >/dev/null || fail python_missing
remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$ctl_old' ] && [ ! -L '$ctl_old' ];
  [ -f '$guard' ] && [ ! -L '$guard' ] && sh -n '$guard';
  grep -Fq 'GUARDIAN_STOCK_RESTORED=confirmed' '$guard';
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  [ ! -e '$trial/guardian-armed' ] && [ ! -e '$trial/launcher.owner' ];
  [ -f '$trial/controller.log' ] && [ ! -L '$trial/controller.log' ];
  grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' '$trial/controller.log';
  [ ! -e '$backup' ] && [ ! -L '$backup' ];
  [ ! -e '$new' ] && [ ! -L '$new' ]" || fail preflight_not_safe

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
remote "cat '$ctl'" > "$tmp/original.sh" || fail source_download
original=$(sha256sum "$tmp/original.sh" | cut -d ' ' -f 1)
python3 "$patcher" "$tmp/original.sh" "$tmp/fixed.sh" || fail unexpected_controller
sh -n "$tmp/fixed.sh" || fail fixed_controller_syntax
fixed=$(sha256sum "$tmp/fixed.sh" | cut -d ' ' -f 1)

# Final write gate includes a digest comparison against the live controller.
remote "set -eu; umask 077;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  [ ! -e '$backup' ] && [ ! -e '$new' ];
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$original' ];
  cp -p '$ctl' '$backup';
  [ \"\$(sha256sum '$backup' | cut -d ' ' -f 1)\" = '$original' ]" \
 || fail original_backup_failed
remote "set -eu; umask 077;
  [ ! -e '$new' ] && [ ! -L '$new' ];
  trap 'rm -f \"$new\"' EXIT;
  cat > '$new';
  [ \"\$(sha256sum '$new' | cut -d ' ' -f 1)\" = '$fixed' ];
  sh -n '$new'; chmod 700 '$new';
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$original' ];
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  mv '$new' '$ctl'" < "$tmp/fixed.sh" || fail upload_failed

remote "set -eu;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$fixed' ];
  [ -f '$backup' ] && [ ! -L '$backup' ];
  [ \"\$(sha256sum '$backup' | cut -d ' ' -f 1)\" = '$original' ];
  grep -Fq 'JACOB_V2_INTERNAL=yes nohup setsid sh \"\$stage/v2-dialogue-trial-r4diag.sh\" detached \"\$stage\"' '$ctl';
  ! grep -Fq 'JACOB_V2_INTERNAL=yes nohup setsid sh \"\$stage/v2-dialogue-trial-r4.sh\" detached \"\$stage\"' '$ctl';
  [ -f '$trial/controller.log' ] && [ ! -L '$trial/controller.log' ];
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null" || fail final_validation_failed
echo R4DIAG_CORRECT_DETACHED_TARGET_STAGED_STOCK_UNTOUCHED
echo R4DIAG_OLD_FAILED_TRIAL_PRESERVED
echo R4DIAG_NO_LIVE_RUN
