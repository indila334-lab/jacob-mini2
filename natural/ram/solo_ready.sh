# This run is requested explicitly by the owner. Confirm the local agent has
# opened a real input and both stock recovery processes are alive before
# handing over. The phone never participates in the subsequent health checks.
local_ready() {
 owned_lock && owner_alive "$d/owner" && owner_alive "$d/guard" &&
 owner_alive "$d/agent.owner" && unmuted && stock_down &&
 [ ! -e "$d/stop" ] && [ ! -e "$d/exit" ] &&
 plain "$d/prompt" && grep -Eq '^[0-9]+ (ARMED|READY)$' "$d/prompt"
}

handover() {
 [ "$solo" != yes ] || return 0
 if plain "$d/request" && local_ready; then
  # The agent has already read its private configuration into RAM.
  rm -f "$d/client.json" || return 1
  echo "$run" > "$d/solo.tmp" && mv "$d/solo.tmp" "$d/solo" || return 1
  solo=yes
  return 0
 fi
 # Retain the former startup grace period if the launcher disappears before
 # requesting the handover. This is never a deadline on a conversation.
 pending=$((pending+1))
 [ "$pending" -le 65 ]
}
