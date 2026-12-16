package main

import (
	"context"
	"encoding/json"
	"fmt"
	"regexp"
	"time"
)

// A device can belong to several groups. Only use a native group command
// for one exact, independently re-read set of explicitly selected lights.
var groupKey = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,128}$`)

func sharedGroup(sets [][]string) string {
	if len(sets) < 2 {
		return ""
	}
	counts := map[string]int{}
	for i, set := range sets {
		for _, id := range set {
			if groupKey.MatchString(id) && counts[id] == i {
				counts[id]++
			}
		}
	}
	candidate := ""
	for id, n := range counts {
		if n != len(sets) {
			continue
		}
		if candidate != "" {
			return ""
		}
		candidate = id
	}
	return candidate
}

func (h *homeAPI) confirmGroup(ctx context.Context, id string, refs []lightRef) string {
	group, fail := h.request(ctx, "/groups/"+id, nil)
	if fail != "" {
		return fail
	}
	if group.ID != id || !lightKind(group.Type) || len(group.Devices) != len(refs) {
		return "GROUP_CHANGED"
	}
	if group.State != "online" {
		return "OFFLINE"
	}
	selected := map[string]string{}
	for _, d := range refs {
		selected[d.ID] = d.Type
	}
	for _, d := range group.Devices {
		if !lightKind(d.Type) || selected[d.ID] != d.Type {
			return "GROUP_CHANGED"
		}
		delete(selected, d.ID)
	}
	switches := 0
	for _, c := range group.Capabilities {
		if c.Type == onOff {
			switches++
		}
	}
	if switches != 1 || len(selected) != 0 {
		return "GROUP_CHANGED"
	}
	return ""
}

type switchReport struct {
	subject, route, reason                      string
	targets, requested, done, observed, unknown int
}

func (r switchReport) event() string {
	return fmt.Sprintf("SWITCH_RESULT=%s,%s,%d,%d,%d,%d,%d,%s", r.subject, r.route, r.targets, r.requested, r.done, r.observed, r.unknown, r.reason)
}

func (r switchReport) describe() string {
	detail := fmt.Sprintf("В нужном состоянии %d из %d.", r.observed, r.targets)
	if r.unknown > 0 {
		detail += fmt.Sprintf(" Нет данных о состоянии %d.", r.unknown)
	}
	switch r.reason {
	case "FORBIDDEN":
		detail += " Проверь доступ к управлению светом."
	case "OFFLINE", "UNREACHABLE":
		detail += " Яндекс сообщил о недоступности устройства."
	case "BUSY":
		detail += " Устройство занято."
	case "NOTFOUND":
		detail += " Яндекс не нашёл устройство."
	case "POWER":
		detail += " По данным Яндекса устройство выключено."
	case "MIXED":
		detail += " Устройства вернули разные ошибки."
	case "DECLINED", "INVALID":
		detail += " Устройство отклонило команду."
	}
	return "нет подтверждения всей команды. " + detail
}

// Provider messages, error strings, request IDs and device IDs must not leak
// through the terminal or the local MCP tool.
func ackReason(a actionResult) string {
	switch a.ErrorCode {
	case "DEVICE_OFFLINE":
		return "OFFLINE"
	case "DEVICE_UNREACHABLE":
		return "UNREACHABLE"
	case "DEVICE_NOT_FOUND", "UNKNOWN_DEVICE":
		return "NOTFOUND"
	case "DEVICE_OFF":
		return "POWER"
	case "DEVICE_BUSY":
		return "BUSY"
	case "ACTION_FORBIDDEN", "REMOTE_CONTROL_DISABLED", "ACCOUNT_LINKING_ERROR", "UNKNOWN_USER":
		return "FORBIDDEN"
	case "INVALID_ACTION", "INVALID_VALUE", "UNACCEPTABLE_CAPABILITY", "UNKNOWN_CAPABILITY", "NOT_SUPPORTED_IN_CURRENT_MODE":
		return "INVALID"
	}
	if a.Status == "ERROR" || a.ErrorCode != "" {
		return "DECLINED"
	}
	return "MALFORMED"
}

// An arbitrary last reply must not determine the reason for the whole group.
func (r *switchReport) issue(reason string) {
	if r.reason == "OK" {
		r.reason = reason
	} else if r.reason != reason {
		r.reason = "MIXED"
	}
}

func (r *switchReport) assess(devices []deviceReply, expected map[string]bool) {
	r.reason = "OK"
	seen := map[string]bool{}
	for _, d := range devices {
		if !expected[d.ID] || seen[d.ID] {
			r.issue("UNEXPECTED")
			continue
		}
		seen[d.ID] = true
		if d.ActionResult.Status != "" && d.ActionResult.Status != "DONE" || d.ActionResult.ErrorCode != "" {
			r.issue(ackReason(d.ActionResult))
			continue
		}
		var ack actionState
		if len(d.Capabilities) != 1 || d.Capabilities[0].Type != onOff || json.Unmarshal(d.Capabilities[0].State, &ack) != nil || ack.Instance != "on" {
			r.issue("MALFORMED")
			continue
		}
		if ack.ActionResult.Status != "DONE" || ack.ActionResult.ErrorCode != "" {
			r.issue(ackReason(ack.ActionResult))
			continue
		}
		r.done++
	}
	if r.reason == "OK" && r.done != len(expected) {
		r.reason = "MISSING"
	}
}

// Read all lights once per pass so a slow first light cannot hide changes to
// the others. Even partial success is re-read. Writes are never retried.
func (h *homeAPI) readBack(ctx context.Context, refs []lightRef, on bool, r *switchReport) string {
	for {
		r.observed = 0
		r.unknown = 0
		first := ""
		for i, ref := range refs {
			if ctx.Err() != nil || !h.allowed() {
				r.unknown += len(refs) - i
				if first == "" {
					first = "BLOCKED"
				}
				break
			}
			value, fail := h.state(ctx, ref, nil)
			if fail != "" {
				r.unknown++
				if first == "" {
					first = fail
				}
				if fail == "AUTH" || fail == "RATE_LIMIT" || fail == "BLOCKED" {
					r.unknown += len(refs) - i - 1
					break
				}
			} else if value == on {
				r.observed++
			}
		}
		if r.reason != "OK" {
			return "PARTIAL"
		}
		if first != "" {
			return "CHECK_" + first
		}
		if r.observed == len(refs) {
			return "VERIFIED"
		}
		select {
		case <-ctx.Done():
			return "UNCONFIRMED"
		case <-time.After(750 * time.Millisecond):
		}
	}
}

func (h *homeAPI) change(ctx context.Context, refs []lightRef, on bool, changed map[string]bool, single bool, r *switchReport) string {
	r.targets = len(refs)
	r.route = "DEVICES"
	groups := make([][]string, len(refs))
	need := map[string]bool{}
	action := []any{map[string]any{"type": onOff, "state": map[string]any{"instance": "on", "value": on}}}
	var batch []any
	for i, ref := range refs {
		value, fail := h.state(ctx, ref, &groups[i])
		if fail != "" {
			return fail
		}
		if value == on {
			continue
		}
		need[ref.ID] = true
		changed[ref.ID] = true
		batch = append(batch, map[string]any{"id": ref.ID, "actions": action})
	}
	group := sharedGroup(groups)
	// Group GET values can remain stale after a wall switch, even on a
	// fresh session. One new, explicit request sets the exact native group
	// once. A matching initial value cannot prove a transition.
	matching := len(batch) == 0
	if matching && !(single && group != "") {
		return "ALREADY"
	}
	path := "/devices/actions"
	body := map[string]any{"devices": batch}
	if single && group != "" {
		if fail := h.confirmGroup(ctx, group, refs); fail != "" {
			return fail
		}
		// Exactly one route for the whole request. Never retry an uncertain
		// group write. Direct mode keeps the same membership check and asks
		// each pinned lamp for the absolute state, including stale matches.
		if h.cfg.DirectLights {
			batch = nil
			for _, ref := range refs {
				batch = append(batch, map[string]any{"id": ref.ID, "actions": action})
			}
			body = map[string]any{"devices": batch}
		} else {
			r.route = "GROUP"
			path = "/groups/" + group + "/actions"
			body = map[string]any{"actions": action}
		}
		for _, ref := range refs {
			need[ref.ID] = true
		}
	}
	data, err := json.Marshal(body)
	if err != nil {
		return "FORMAT"
	}
	r.requested = len(need)
	reply, fail := h.request(ctx, path, data)
	if fail != "" {
		return "ACTION_" + fail
	}
	r.assess(reply.Devices, need)
	status := h.readBack(ctx, refs, on, r)
	if matching && status == "VERIFIED" {
		status = "ACKNOWLEDGED"
	}
	if h.observe != nil {
		h.observe(r.event())
	}
	return status
}
