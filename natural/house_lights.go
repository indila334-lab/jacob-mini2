package main

import (
	"context"
	"encoding/json"
	"strings"
	"time"
)

// The five roles are the explicitly selected map. Never enumerate or infer
// new targets from discovery, and never save names or Yandex identifiers.
var houseRoles = []string{"extra3", "extra1", "extra2", "backlight", "backlight2"}
var houseCounts = map[string]int{"extra3": 2, "extra1": 3, "extra2": 3, "backlight": 1, "backlight2": 1}

func houseAlias(s string) string {
	switch s {
	case "коридор", "в коридоре", "свет в коридоре", "коридор свет", "свет коридора":
		return "extra3"
	case "люстра", "люстру", "свет люстры", "свет на люстре":
		return "extra1"
	case "кухня", "кухню", "на кухне", "на кухню", "свет на кухне", "свет на кухню", "кухня свет", "свет кухни":
		return "extra2"
	case "первую подсветку", "подсветку один", "подсветку 1", "подсветку номер один", "подсветку номер 1", "подсветку первую":
		return "backlight"
	case "вторую подсветку", "подсветку два", "подсветку 2", "подсветку номер два", "подсветку номер 2", "подсветку вторую":
		return "backlight2"
	}
	return ""
}

func houseMap(cfg *homeConfig) bool {
	if !cfg.valid() || len(cfg.Lights) != len(houseRoles) {
		return false
	}
	for role, n := range houseCounts {
		if len(cfg.Lights[role]) != n {
			return false
		}
	}
	seen := map[string]bool{}
	for name, role := range cfg.Words {
		if bound := houseAlias(name); bound != "" {
			if bound != role {
				return false
			}
			seen[role] = true
		}
	}
	return seen["extra1"] && seen["extra2"] && seen["extra3"]
}

// This accepts only one complete positive imperative. Never continue a
// previous action, search for a word inside a sentence, or use assistant text.
func houseIntent(cfg *homeConfig, text string) ([]string, bool) {
	s := switchRequest(text)
	verb, target, ok := strings.Cut(s, " ")
	if !ok || (verb != "включи" && verb != "выключи" && verb != "зажги" && verb != "погаси") {
		return nil, false
	}
	on := verb == "включи" || verb == "зажги"
	if strings.ContainsAny(target, "?!.,:;«»") {
		return nil, false
	}
	switch target {
	case "весь свет":
		return houseRoles, on
	case "обе подсветки", "две подсветки":
		return []string{"backlight", "backlight2"}, on
	case "свет", "подсветку", "всё", "все", "лампу", "лампочку", "":
		return nil, false
	}
	for _, part := range strings.Fields(target) {
		switch part {
		case "не", "нет", "и", "или", "потом", "отмена", "отмени", "включи", "выключи", "погаси", "зажги":
			return nil, false
		}
	}
	role := houseAlias(target)
	if x := cfg.Words[target]; x != "" {
		if role != "" && x != role {
			return nil, false
		}
		role = x
	}
	if houseCounts[role] == 0 {
		return nil, false
	}
	return []string{role}, on
}

type houseRow struct {
	Turn          int
	Role          string
	On            bool
	Route         string
	Before, After string
	Done          int
	Result        string
}

func (r houseRow) complete() bool {
	return r.Result == "OK" && r.Done == houseCounts[r.Role] && len(r.After) == r.Done && strings.Count(r.After, stateDigit(r.On)) == r.Done
}
func stateDigit(on bool) string {
	if on {
		return "1"
	}
	return "0"
}

// A fresh GET of the exact bound group is required even for the batch route.
// One single-group request uses the route already proven on this Mini 2.
// Both strips and the explicit whole-home request use one device batch.
func (h *homeAPI) houseChange(ctx context.Context, roles []string, on bool) []houseRow {
	c, cancel := context.WithTimeout(ctx, 25*time.Second)
	defer cancel()
	var rows []houseRow
	var batch []any
	var group string
	action := []any{map[string]any{"type": onOff, "state": map[string]any{"instance": "on", "value": on}}}
	expected := map[string]int{}
	failed := ""
	for i, role := range roles {
		refs := h.cfg.Lights[role]
		row := houseRow{Role: role, On: on, Route: "DEVICES", After: strings.Repeat("?", len(refs)), Result: "BLOCKED"}
		groups := make([][]string, len(refs))
		for j, ref := range refs {
			if _, ok := expected[ref.ID]; ok {
				return nil
			}
			expected[ref.ID] = i
			value, err := h.state(c, ref, &groups[j])
			if err != "" {
				row.Before += "?"
				if failed == "" {
					failed = err
				}
				continue
			}
			row.Before += stateDigit(value)
			batch = append(batch, map[string]any{"id": ref.ID, "actions": action})
		}
		if len(refs) > 1 && failed == "" {
			group = sharedGroup(groups)
			if group == "" {
				failed = "GROUP_CHANGED"
			} else {
				failed = h.confirmGroup(c, group, refs)
			}
			if len(roles) == 1 {
				row.Route = "GROUP"
			}
		}
		rows = append(rows, row)
	}
	fail := func(reason string) []houseRow {
		for i := range rows {
			rows[i].Result = reason
		}
		return rows
	}
	if failed != "" {
		return fail(failed)
	}
	if len(rows) == 0 || len(batch) == 0 || !h.allowed() || c.Err() != nil {
		return fail("BLOCKED")
	}
	path := "/devices/actions"
	body := map[string]any{"devices": batch}
	if rows[0].Route == "GROUP" {
		path = "/groups/" + group + "/actions"
		body = map[string]any{"actions": action}
	}
	// No write retry, even after network loss or a stale matching initial state.
	data, err := json.Marshal(body)
	if err != nil {
		return fail("FORMAT")
	}
	reply, reason := h.request(c, path, data)
	if reason != "" {
		return fail("ACTION_" + reason)
	}
	replies := make([][]deviceReply, len(rows))
	for _, d := range reply.Devices {
		n, ok := expected[d.ID]
		if !ok {
			return fail("UNEXPECTED")
		}
		replies[n] = append(replies[n], d)
	}
	for i := range rows {
		want := map[string]bool{}
		for _, ref := range h.cfg.Lights[rows[i].Role] {
			want[ref.ID] = true
		}
		var report switchReport
		report.assess(replies[i], want)
		rows[i].Result = report.reason
		rows[i].Done = report.done
	}
	// Poll only reads. Keep one result for every member, in original order.
	for pass := 0; pass < 3; pass++ {
		if pass > 0 {
			select {
			case <-c.Done():
				return rows
			case <-time.After(750 * time.Millisecond):
			}
		}
		again := false
		for i := range rows {
			row := &rows[i]
			if pass > 0 && (row.complete() || row.Result != "OK") {
				continue
			}
			row.After = ""
			for _, ref := range h.cfg.Lights[row.Role] {
				v, err := h.state(c, ref, nil)
				if err != "" {
					row.After += "?"
					if row.Result == "OK" {
						row.Result = "CHECK_" + err
					}
					if err == "AUTH" || err == "RATE_LIMIT" || err == "BLOCKED" {
						row.After += strings.Repeat("?", houseCounts[row.Role]-len(row.After))
						return rows
					}
				} else {
					row.After += stateDigit(v)
				}
			}
			if !row.complete() && row.Result == "OK" {
				again = true
			}
		}
		if !again {
			break
		}
	}
	for i := range rows {
		if rows[i].Result == "OK" && !rows[i].complete() {
			rows[i].Result = "UNCONFIRMED"
		}
	}
	return rows
}
