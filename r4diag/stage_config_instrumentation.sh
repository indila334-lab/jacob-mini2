#!/data/data/com.termux/files/usr/bin/bash
# Stage failure-site instrumentation in the same R4diag controller version.
# Retain previous failed trial & log; never launch a trial or stop stock Alice.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = '--stage-only' ] || { echo 'usage: --stage-only'; exit 2; }
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || exit 2
ctl="$stage/v2-dialogue-trial-r4diag.sh"
trial="$stage/v2-dialogue-trial-r4diag"
guard="$stage/v2-guardian-r4diag.sh"
patcher="$HOME/jacob-r4diag/instrument_config_failure.py"
remote() {
  ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
    -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
fail(){ echo "R4DIAG_INSTRUMENT_ERROR=$1"; exit 1; }
[ -f "$patcher" ] && [ ! -L "$patcher" ] || fail missing_pinned_patcher
[ -f "$HOME/jacob-r4diag/r4diag-phone.sh" ] || fail missing_prepared_pack
bash "$HOME/jacob-r4diag/r4diag-phone.sh" --verify || fail old_pack_not_verified
remote "set -eu;
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ -f '$guard' ] && [ ! -L '$guard' ];
  grep -Fq 'GUARDIAN_STOCK_RESTORED=confirmed' '$guard';
  [ -d '$trial' ] && [ ! -L '$trial' ];
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  [ ! -e '$trial/guardian-armed' ] && [ ! -e '$trial/launcher.owner' ];
  [ -f '$trial/controller.log' ] && [ ! -L '$trial/controller.log' ];
  grep -Fq 'JACOB_CONVERSATION_ERROR=config_permissions' '$trial/controller.log'" || fail old_trial_not_safe_to_touch_controller

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
remote "cat '$ctl'" > "$tmp/original.sh" || fail read_controller_failed
original=$(sha256sum "$tmp/original.sh" | cut -d ' ' -f 1)
python3 "$patcher" "$tmp/original.sh" "$tmp/patched.sh" || fail unexpected_controller_version
sh -n "$tmp/patched.sh" || fail patched_shell_syntax
patched=$(sha256sum "$tmp/patched.sh" | cut -d ' ' -f 1)
backup="$ctl.before-config-probe.sh"
new="$ctl.config-probe.new"
remote "set -eu; umask 077;
  [ -f '$ctl' ] && [ ! -L '$ctl' ];
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$original' ];
  [ ! -e '$backup' ] && [ ! -L '$backup' ];
  [ ! -e '$new' ] && [ ! -L '$new' ];
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  cp -p '$ctl' '$backup';
  [ \"\$(sha256sum '$backup' | cut -d ' ' -f 1)\" = '$original' ]" || fail backup_failed
remote "set -eu; umask 077;
  [ ! -e '$new' ] && [ ! -L '$new' ];
  trap 'rm -f \"$new\"' EXIT;
  cat > '$new';
  [ \"\$(sha256sum '$new' | cut -d ' ' -f 1)\" = '$patched' ];
  sh -n '$new'; chmod 700 '$new';
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$original' ];
  [ ! -e '$trial/stock-stop-attempted' ] && [ ! -e '$trial/armed' ];
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null;
  mv '$new' '$ctl'" < "$tmp/patched.sh" || fail transfer_failed
remote "set -eu;
  [ -f '$ctl' ] && [ ! -L '$ctl' ] && sh -n '$ctl';
  [ \"\$(sha256sum '$ctl' | cut -d ' ' -f 1)\" = '$patched' ];
  grep -Fq 'R4DIAG_CONFIG_FAIL_CONTEXT' '$ctl';
  [ -f '$backup' ] && [ ! -L '$backup' ];
  [ \"\$(sha256sum '$backup' | cut -d ' ' -f 1)\" = '$original' ];
  [ -f '$trial/controller.log' ];
  pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null" || fail after_install_check_failed
echo R4DIAG_CONFIG_FAILURE_INSTRUMENTATION_STAGED_STOCK_UNTOUCHED
echo R4DIAG_PREVIOUS_FAILED_TRIAL_PRESERVED
echo R4DIAG_NO_LIVE_RUN
