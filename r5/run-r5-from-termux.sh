#!/data/data/com.termux/files/usr/bin/bash
# EXPLICIT OWNER LIVE R5 TRIAL: THREE sequential questions on physical Mini2.
# Never reuse R4 controller/guardian namespace. One XiaoZhi session in new ARM.
# Credentials only in chmod 600 temporary file, removed even on failure.
set -euo pipefail
umask 077
[ "$#" -eq 1 ] && [ "$1" = "--three-live-turns" ] || { echo "R5_USAGE=--three-live-turns";exit 2; }
fail(){ echo "R5_PHONE_ERROR=$1";exit 1; }
home="$HOME/jacob-r4diag"
stage=$(cat "$HOME/.jacob-frontend-stage" 2>/dev/null || true)
[[ "$stage" =~ ^/dev/shm/jacob-frontend\.[A-Za-z0-9]+$ ]] || fail unexpected_stage
[ -f "$home/r4diag-phone.sh" ] && [ ! -L "$home/r4diag-phone.sh" ] || fail current_R4diag_phone_runner_missing
remote(){
 ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 \
   -i "$HOME/alice-mini2-phone" -p 2222 root@192.168.0.109 "$@"
}
bash "$home/r4diag-phone.sh" --verify || fail R4diag_prior_verify
remote "sh -s -- '$stage'" <<'REMOTE_PREFLIGHT' || fail R5_installed_files_not_ready
set -eu
d=$1
[ -d "$d/v2-binaries-r5" ] && [ ! -L "$d/v2-binaries-r5" ]
[ -x "$d/v2-dialogue-trial-r5.sh" ] && [ ! -L "$d/v2-dialogue-trial-r5.sh" ]
[ -x "$d/v2-guardian-signal-r5.sh" ] && [ ! -L "$d/v2-guardian-signal-r5.sh" ]
sh -n "$d/v2-dialogue-trial-r5.sh" && sh -n "$d/v2-guardian-signal-r5.sh"
[ ! -e "$d/v2-dialogue-trial-r5" ] && [ ! -L "$d/v2-dialogue-trial-r5" ]
[ ! -e /dev/shm/jacob-independent-capture.lock ]
pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null
sha(){ sha256sum "$1" | cut -d ' ' -f 1; }
b="$d/v2-binaries-r5"
r4="$d/v2-binaries-r4diag"
[ "$(sha "$b/jacob-auto-connector-arm")" = 8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716 ]
[ "$(sha "$b/jacob_stream_capture")" = b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c ]
[ "$(sha "$b/jacob_followup_capture")" = 76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6 ]
[ "$(sha "$b/pcm-output-armhf")" = "$(sha "$r4/pcm-output-armhf")" ]
echo R5_PHONE_SEPARATE_BINARY_PINS_VERIFIED=yes
REMOTE_PREFLIGHT

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Reuse the same owner-held XiaoZhi endpoint credentials used by the earlier
# R2/R3/R4 phone runner, never publish, print, or persist the JSON in GitHub.
python3 - "$tmp/client.json" <<'PY' || fail local_xiaozhi_config_missing_or_invalid
import os,json,sys
from pathlib import Path
from urllib.parse import urlparse
p=Path.home()
try:
 test=json.loads((p/"xiaozhi_test.json").read_text())
 endpoint=json.loads((p/"xiaozhi_response.json").read_text())["websocket"]
 data={"url":endpoint["url"],"token":endpoint["token"],
       "mac":test["mac"],"uuid":test["uuid"]}
 if any(not isinstance(v,str) or not v for v in data.values()):raise ValueError("fields")
 url=urlparse(data["url"])
 if url.scheme!="wss" or not url.hostname or url.username or url.password:raise ValueError("wss")
 fd=os.open(sys.argv[1],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"w") as f:json.dump(data,f)
except (OSError,ValueError,TypeError,KeyError,AttributeError):
 raise SystemExit("R5_LOCAL_XIAOZHI_CREDENTIAL_SOURCES_NOT_FOUND_OR_INVALID")
PY

remote "JACOB_R5_TURNS=3 JACOB_R5_OPTIN=yes_r5_multiturn sh '$stage/v2-dialogue-trial-r5.sh' launch '$stage'" < "$tmp/client.json" || fail R5_owner_launch_failed
rm -f "$tmp/client.json"
trial="$stage/v2-dialogue-trial-r5"
# The prompt is driven by independent atomic files emitted from actual Rust
# readiness events by R5 Go, NOT by parsing controller.log.  Missing log or a
# failed text parser must never stop the hardware conversation.
readiness(){
 local turn="$1" seconds="$2" n state
 for ((n=0;n<seconds;n++));do
  state=$(remote "sh -s -- '$trial' '$turn'" <<'REMOTE_READY'
set -eu
d=$1; turn=$2
case "$turn" in 1|2|3) ;; *) exit 2 ;; esac
# A READY file is a historical event; an ended session cannot listen.
# Check the authoritative completion receipt first to avoid a stale prompt.
if [ -f "$d/exit" ];then
 echo ENDED
elif [ -f "$d/ready-turn-$turn" ] && [ ! -L "$d/ready-turn-$turn" ];then
 echo READY
else
 echo WAITING
fi
REMOTE_READY
) || { echo R5_READINESS_SSH_ERROR;return 1; }
  # Distinguish a finished Go session from a capture that never became READY.
  case "$state" in READY)return 0;;ENDED)return 3;;WAITING)sleep 1;;*)echo "R5_UNKNOWN_READY_STATE=$state";return 1;;esac
 done
 return 1
}
# Status reporting is OBSERVE-only. An ended session must not be relabelled
# as a second-microphone failure. Read only R5 receipts and numeric errors.
report_ended_session(){
 local turn="$1"
 echo "R5_SESSION_ENDED_BEFORE_PROMPT_TURN=$turn"
 remote "sh -s -- '$trial'" <<'REMOTE_ENDED_OUTCOME' || echo R5_OUTCOME_RECEIPTS_UNAVAILABLE
set -eu
d=$1
if [ -f "$d/exit" ];then
 read -r rc < "$d/exit" || rc=unknown
 echo "R5_SESSION_EXIT=$rc"
fi
if [ -f "$d/restored" ];then
 echo "R5_STOCK_RESTORED=yes"
else
 echo "R5_STOCK_RESTORED=not_confirmed"
fi
if [ -f "$d/controller.log" ] && [ -r "$d/controller.log" ];then
 grep -E '^JACOB_(V2_LAUNCHER_EXIT=|CONVERSATION_ERROR=|AUTO_CONNECTOR_ERROR:|DIALOGUE_BACKEND_CLOSED|DIALOGUE_TURNS_COMPLETED=|V2_RESTORE=|V2_Q_START_EXIT=)' "$d/controller.log" | tail -n 20 || :
else
 echo "R5_DIAGNOSTIC=unavailable"
fi
REMOTE_ENDED_OUTCOME
}
echo R5_WAITING_FOR_FIRST_MIC
if readiness 1 60;then
 echo 'ГОВОРИ: Алиса, расскажи, почему снег белый.'
else
 rc=$?
 if [ "$rc" -eq 3 ];then
  report_ended_session 1
  fail R5_session_ended_before_turn_1
 fi
 echo R5_FIRST_MIC_NOT_READY;fail R5_first_capture_not_ready
fi
if readiness 2 125;then
 echo 'ВТОРОЙ ВОПРОС БЕЗ «АЛИСА»: А почему иногда бывает розовый снег?'
else
 rc=$?
 if [ "$rc" -eq 3 ];then
  report_ended_session 2
  fail R5_session_ended_before_turn_2
 fi
 echo R5_SECOND_MIC_NOT_READY;fail R5_second_capture_not_ready
fi
if readiness 3 125;then
 echo 'ТРЕТИЙ ВОПРОС БЕЗ «АЛИСА»: А где такой снег чаще всего встречается?'
else
 rc=$?
 if [ "$rc" -eq 3 ];then
  report_ended_session 3
  fail R5_session_ended_before_turn_3
 fi
 echo R5_THIRD_MIC_NOT_READY;fail R5_third_capture_not_ready
fi
n=0
while [ "$n" -lt 480 ];do
 if remote "test -f '$trial/exit'";then break;fi
 sleep 2;n=$((n+2))
done
remote "sh '$stage/v2-dialogue-trial-r5.sh' status '$stage'" || fail R5_trial_or_stock_restoration_failed
echo R5_PHYSICAL_RESULT_PRINTED_CHECK_THREE_REPLIES_AND_RESTORE
