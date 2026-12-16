package main

// Use the original light-control files from each Switch2 and Switch3 ZIP.
// The phone and speaker tests share the same synthetic household. All API
// responses, including writes, are handled in memory by this transport.
import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"testing"
)

type mapTransport struct {
	t              *testing.T
	data           map[string]json.RawMessage
	refs           []lightRef
	path           string
	before, reject bool
	reads          map[string]int
	writes         int
}

func (m *mapTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.URL.Host != "test.invalid" {
		m.t.Fatal("unexpected host")
	}
	key := req.URL.Path
	var obj map[string]any
	if req.Method == http.MethodGet {
		if json.Unmarshal(m.data[key], &obj) != nil {
			m.t.Fatal("unexpected read")
		}
		if strings.HasPrefix(key, "/v1.0/devices/") {
			id := obj["id"].(string)
			m.reads[id]++
			for _, cap := range obj["capabilities"].([]any) {
				c := cap.(map[string]any)
				if c["type"] == onOff {
					c["state"].(map[string]any)["value"] = m.before != (m.writes > 0 && !m.reject)
				}
			}
		}
	} else {
		m.writes++
		if req.Method != http.MethodPost || key != m.path || m.writes != 1 {
			m.t.Fatal("wrong write route or repeated write")
		}
		defer req.Body.Close()
		type action struct {
			Type  string
			State actionState
		}
		var msg struct {
			Actions []action
			Devices []struct {
				ID      string
				Actions []action
			}
		}
		if json.NewDecoder(req.Body).Decode(&msg) != nil {
			m.t.Fatal("invalid body")
		}
		acts := msg.Actions
		if len(m.refs) == 1 {
			if len(msg.Devices) != 1 || msg.Devices[0].ID != m.refs[0].ID || len(acts) != 0 {
				m.t.Fatal("wrong strip")
			}
			acts = msg.Devices[0].Actions
		} else if len(msg.Devices) != 0 {
			m.t.Fatal("unexpected device batch")
		}
		if len(acts) != 1 || acts[0].Type != onOff || acts[0].State.Instance != "on" ||
			acts[0].State.Value == nil || *acts[0].State.Value == m.before {
			m.t.Fatal("wrong action")
		}
		ack := map[string]string{"status": "DONE"}
		if m.reject {
			ack = map[string]string{"status": "ERROR", "error_code": "DEVICE_OFFLINE"}
		}
		var replies []any
		for _, ref := range m.refs {
			cap := map[string]any{"type": onOff, "state": map[string]any{"instance": "on", "action_result": ack}}
			replies = append(replies, map[string]any{"id": ref.ID, "capabilities": []any{cap}})
		}
		obj = map[string]any{"status": "ok", "devices": replies}
	}
	raw, err := json.Marshal(obj)
	if err != nil {
		return nil, err
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(bytes.NewReader(raw))}, nil
}

func TestPublishedSwitchCounts(t *testing.T) {
	var f struct {
		Config    homeConfig
		Responses map[string]json.RawMessage
		Numbered  bool
	}
	b, err := os.ReadFile("fixture.json")
	if err != nil || json.Unmarshal(b, &f) != nil || !f.Config.valid() {
		t.Fatal("fixture")
	}
	for _, tc := range []struct {
		role, word, tag string
		size            int
	}{
		{"extra1", "свет на кухне", "OTHER", 3}, {"extra2", "люстру", "OTHER", 3},
		{"extra3", "свет в коридоре", "OTHER", 2}, {"backlight", "первую подсветку", "BACKLIGHT", 1},
		{"backlight2", "вторую подсветку", "BACKLIGHT2", 1},
	} {
		if f.Numbered && tc.tag == "OTHER" {
			tc.tag = "GROUP" + strings.TrimPrefix(tc.role, "extra")
		}
		for _, step := range []string{"ON", "OFF", "OFFLINE"} {
			t.Run(tc.role+"_"+step, func(t *testing.T) {
				refs := f.Config.Lights[tc.role]
				m := &mapTransport{t: t, data: f.Responses, refs: refs, reads: map[string]int{},
					before: step == "OFF", reject: step == "OFFLINE"}
				route := "GROUP"
				m.path = "/v1.0/groups/private-group-" + tc.role + "/actions"
				if tc.size == 1 {
					m.path = "/v1.0/devices/actions"
					route = "DEVICES"
				}
				h := homeClient(&f.Config, func() bool { return true })
				h.root = "https://test.invalid/v1.0"
				h.http.Transport = m
				var traces, actions []string
				h.observe = func(v string) { traces = append(traces, v) }
				command, tag := "Включи "+tc.word, tc.tag+"_ON_VERIFIED"
				if m.before {
					command = "Можешь выключить " + tc.word + "?"
					tag = tc.tag + "_OFF_VERIFIED"
				}
				ok, reason := tc.size, "OK"
				if m.reject {
					ok, reason, tag = 0, "OFFLINE", tc.tag+"_ON_PARTIAL"
				}
				answer := h.control(t.Context(), command, func(v string) { actions = append(actions, v) })
				subject := ""
				if f.Numbered {
					subject = tc.tag + "_ON,"
					if m.before {
						subject = tc.tag + "_OFF,"
					}
				}
				want := fmt.Sprintf("SWITCH_RESULT=%s%s,%d,%d,%d,%d,0,%s", subject, route, tc.size, tc.size, ok, ok, reason)
				if strings.Join(traces, " ") != want || strings.Join(actions, " ") != tag ||
					m.writes != 1 || len(m.reads) != tc.size || strings.Contains(answer, "private") {
					t.Fatal(traces, actions, m.writes, len(m.reads))
				}
				for _, r := range refs {
					if m.reads[r.ID] != 2 {
						t.Fatal("missing before/after read")
					}
				}
			})
		}
	}
}
