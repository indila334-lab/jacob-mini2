# Appended to the pinned common.sh. All mutable paths are below a new tmpfs run.
discard_payload() {
 [ -d "$base" ] && [ ! -L "$base" ] && [ -d "$v" ] && [ ! -L "$v" ] || return 1
 rm -f "$v/agent" "$v/capture" "$v/pcm-output-armhf"
}

seal_result() {
 owned_lock && plain "$d/outcome.json" && valid_outcome "$d/outcome.json" "$run" "$release" &&
 [ "$(cat "$d/go-exit")" = 0 ] && [ "$(cat "$d/restore")" = confirmed ] &&
 stock_up && stock_config || return 1
 sha "$d/outcome.json" > "$d/result.tmp" && mv "$d/result.tmp" "$d/result.sha256"
}

# This trial has a phone-only archive. Unattended loss of the monitoring
# connection returns to stock, even while the agent is waiting for the name.
phone_present() {
 tick=$(cat "$d/phone" 2>/dev/null || :)
 if [ "$last_phone" = "$tick" ]; then
  phone_quiet=$((phone_quiet+1))
 else
  phone_quiet=0
  last_phone=$tick
 fi
 [ "$phone_quiet" -le 65 ]
}
