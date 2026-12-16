package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSwitchPhrasing(t *testing.T) {
	for s, want := range map[string]string{
		"Можешь выключить свет у окна?":                         "выключи свет у окна",
		"Можешь, пожалуйста, включить свет у окна.":             "включи свет у окна",
		"Джейкоб, можешь ты выключить свет у окна, пожалуйста?": "выключи свет у окна",
		"Пожалуйста, включи свет у окна.":                       "включи свет у окна",
	} {
		if switchRequest(s) != want {
			t.Fatalf("verb %s", s)
		}
	}
	for _, text := range []string{"Спасибо, Джейкоб! Закончили.", "Джейкоб, закончили. Спасибо!"} {
		if !finishCommand(text) {
			t.Fatal(text)
		}
	}
	for _, text := range []string{"Спасибо", "Джейкоб, мы не закончили", "Джейкоб, спасибо за вчера", "Расскажи, как Джейкоб и я закончили", "Не говори Джейкоб закончили", "закончили"} {
		if finishCommand(text) {
			t.Fatal(text)
		}
	}
	cfg := fixtureHouse()
	delete(cfg.Lights, "lamp")
	delete(cfg.Words, "комплект")
	calls := 0
	h := homeClient(cfg, func() bool { calls++; return false })
	for _, s := range []string{"Не можешь включить свет у окна?", "Ты сказал, что можешь включить свет у окна", "Можешь не выключать свет у окна?", "Включи лампу?", "Если выйду, включи свет у окна", "Можешь выключить свет у окна и все розетки?", "Включи несуществующую зону"} {
		if h.control(t.Context(), s, func(string) { t.Fatal("unexpected action", s) }) != "" {
			t.Fatal(s)
		}
	}
	for _, s := range []string{"Выключи вторую лампу", "Включи лампочку номер 5", "Включи лампу"} {
		var tag string
		if h.control(t.Context(), s, func(k string) { tag = k }) == "" || !strings.HasSuffix(tag, "_UNBOUND") {
			t.Fatal(s, tag)
		}
	}
	if calls != 0 {
		t.Fatal("unbound lamp attempted request")
	}
}

// Each response includes a private-looking untrusted field to exercise the
// allowlist. No connections are made by this in-memory transport.
type switchFixture struct {
	t                        *testing.T
	mode                     string
	posts, reads, groupReads int
	on                       bool
	allowed                  bool
}

func (s *switchFixture) RoundTrip(r *http.Request) (*http.Response, error) {
	var response string
	path := r.URL.Path
	if !s.allowed || r.URL.Host != "test.invalid" {
		s.t.Fatal("unsafe request")
	}
	if r.Method == "GET" && strings.HasPrefix(path, "/devices/") {
		s.reads++
		id := strings.TrimPrefix(path, "/devices/")
		if id != "a" && id != "b" {
			s.t.Fatal("unselected lamp")
		}
		groups := `["pinned"]`
		if s.mode == "devices" || s.mode == "devices-error" {
			groups = "[]"
		}
		state := s.on
		if s.posts > 0 && id == "b" && (s.mode == "error" || s.mode == "devices-error") {
			state = false
		}
		response = fmt.Sprintf(`{"status":"ok","id":%q,"type":"devices.types.light","state":"online","groups":%s,"capabilities":[{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":%v}}]}`, id, groups, state)
	} else if r.Method == "GET" && path == "/groups/pinned" {
		s.groupReads++
		second := "b"
		if s.mode == "changed" {
			second = "unexpected"
		}
		if s.mode == "duplicate" {
			second = "a"
		}
		if s.mode == "mute" {
			s.allowed = false
		}
		response = fmt.Sprintf(`{"status":"ok","id":"pinned","type":"devices.types.light","state":"online","devices":[{"id":"a","type":"devices.types.light"},{"id":%q,"type":"devices.types.light"}],"capabilities":[{"type":"devices.capabilities.on_off"}]}`, second)
	} else if r.Method == "POST" {
		s.posts++
		if s.posts != 1 {
			s.t.Fatal("retried POST")
		}
		defer r.Body.Close()
		var body struct {
			Actions []struct {
				Type  string
				State actionState
			}
			Devices []struct{ ID string }
		}
		if json.NewDecoder(r.Body).Decode(&body) != nil {
			s.t.Fatal("body")
		}
		if s.mode == "single" {
			if path != "/devices/actions" || len(body.Devices) != 1 || body.Devices[0].ID != "a" {
				s.t.Fatal("single")
			}
		} else if strings.HasPrefix(s.mode, "devices") {
			if path != "/devices/actions" || len(body.Devices) != 2 || len(body.Actions) != 0 {
				s.t.Fatal("batch")
			}
		} else if path != "/groups/pinned/actions" || len(body.Actions) != 1 || len(body.Devices) != 0 || body.Actions[0].Type != onOff || body.Actions[0].State.Instance != "on" || body.Actions[0].State.Value == nil || *body.Actions[0].State.Value == s.on {
			s.t.Fatal("group")
		}
		s.on = !s.on
		ack := func(id string) string {
			return fmt.Sprintf(`{"id":%q,"capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":{"status":"DONE"}}}]}`, id)
		}
		a, b := ack("a"), ","+ack("b")
		switch s.mode {
		case "single":
			b = ""
		case "missing":
			b = ""
		case "repeat":
			b = "," + a
		case "error":
			b = `,{"id":"b","capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":{"status":"ERROR","error_code":"DEVICE_UNREACHABLE","error_message":"PRIVATE"}}}]}`
		case "devices-error":
			b = `,{"id":"b","action_result":{"status":"ERROR","error_code":"ACTION_FORBIDDEN","error_message":"PRIVATE"}}`
		case "incomplete":
			b = `,{"id":"b","capabilities":[]}`
		case "opaque":
			b = `,{"id":"b","action_result":{"status":"ERROR","error_code":"PRIVATE"}}`
		}
		response = `{"status":"ok","devices":[` + a + b + `]}`
	} else {
		s.t.Fatal(path)
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(response)), Header: http.Header{}}, nil
}

func TestSwitchGroupAndPartialReadback(t *testing.T) {
	if sharedGroup([][]string{{"one", "two"}, {"one", "two"}}) != "" || sharedGroup([][]string{{"../bad"}, {"../bad"}}) != "" || sharedGroup([][]string{{"a", "b"}, {"b", "c"}}) != "b" {
		t.Fatal("group intersection")
	}
	for _, tc := range []struct{ mode, tag, trace string }{
		{"group", "VERIFIED", "GROUP,2,2,2,2,0,OK"},
		{"off", "VERIFIED", "GROUP,2,2,2,2,0,OK"},
		{"devices", "VERIFIED", "DEVICES,2,2,2,2,0,OK"},
		{"changed", "GROUP_CHANGED", ""}, {"duplicate", "GROUP_CHANGED", ""}, {"mute", "ACTION_BLOCKED", ""},
		{"missing", "PARTIAL", "GROUP,2,2,1,2,0,MISSING"},
		{"repeat", "PARTIAL", "GROUP,2,2,1,2,0,UNEXPECTED"},
		{"incomplete", "PARTIAL", "GROUP,2,2,1,2,0,MALFORMED"},
		{"error", "PARTIAL", "GROUP,2,2,1,1,0,UNREACHABLE"},
		{"devices-error", "PARTIAL", "DEVICES,2,2,1,1,0,FORBIDDEN"},
		{"opaque", "PARTIAL", "GROUP,2,2,1,2,0,DECLINED"},
	} {
		t.Run(tc.mode, func(t *testing.T) {
			cfg := fixtureHouse()
			cfg.Lights["extra1"] = []lightRef{{"a", "devices.types.light"}, {"b", "devices.types.light"}}
			s := &switchFixture{t: t, mode: tc.mode, allowed: true, on: tc.mode == "off"}
			h := homeClient(cfg, func() bool { return s.allowed })
			h.root = "https://test.invalid"
			h.http = &http.Client{Transport: s}
			var tag, trace string
			h.observe = func(v string) { trace = v }
			text := "Можешь включить свет у окна?"
			if s.on {
				text = "Можешь выключить свет у окна."
			}
			answer := h.control(t.Context(), text, func(v string) { tag = v })
			prefix := "GROUP1_ON"
			if tc.mode == "off" {
				prefix = "GROUP1_OFF"
			}
			if tag != prefix+"_"+tc.tag || strings.Contains(answer+tag+trace, "PRIVATE") {
				t.Fatal(tc.mode, tag, trace, answer)
			}
			if tc.trace == "" {
				if trace != "" || s.posts != 0 || s.reads != 2 {
					t.Fatal("unsafe request", s)
				}
			} else if trace != "SWITCH_RESULT="+prefix+","+tc.trace || s.posts != 1 || s.reads != 4 {
				t.Fatal(trace, s)
			}
			if tc.tag == "PARTIAL" && !strings.Contains(answer, "нет подтверждения") {
				t.Fatal("false claim")
			}
			if strings.HasPrefix(tc.mode, "devices") != (s.groupReads == 0) {
				t.Fatal("wrong route")
			}
		})
	}
}

func TestSwitchDistinctProviderFailures(t *testing.T) {
	p := progress{dir: t.TempDir()}
	for _, test := range []struct{ code, reason string }{
		{"DEVICE_UNREACHABLE", "UNREACHABLE"}, {"DEVICE_OFFLINE", "OFFLINE"},
		{"DEVICE_BUSY", "BUSY"}, {"DEVICE_NOT_FOUND", "NOTFOUND"},
		{"UNKNOWN_DEVICE", "NOTFOUND"}, {"DEVICE_OFF", "POWER"},
		{"REMOTE_CONTROL_DISABLED", "FORBIDDEN"}, {"PRIVATE", "DECLINED"},
	} {
		r := switchReport{subject: "GROUP3_ON", route: "GROUP", targets: 2, requested: 2}
		err := actionResult{Status: "ERROR", ErrorCode: test.code}
		replies := []deviceReply{{ID: "a", ActionResult: err}, {ID: "b", ActionResult: err}}
		r.assess(replies, map[string]bool{"a": true, "b": true})
		p.notice(r.event())
		if r.reason != test.reason || r.done != 0 || !numericVoice.MatchString(r.event()) ||
			strings.Contains(r.describe()+r.event(), "PRIVATE") {
			t.Fatal(r)
		}
	}
	first := deviceReply{ID: "a", ActionResult: actionResult{Status: "ERROR", ErrorCode: "DEVICE_BUSY"}}
	second := deviceReply{ID: "b", ActionResult: actionResult{Status: "ERROR", ErrorCode: "DEVICE_OFFLINE"}}
	for _, replies := range [][]deviceReply{{first, second}, {second, first}} {
		r := switchReport{subject: "GROUP3_ON", route: "GROUP", targets: 2, requested: 2}
		r.assess(replies, map[string]bool{"a": true, "b": true})
		if r.reason != "MIXED" || r.done != 0 || !numericVoice.MatchString(r.event()) {
			t.Fatal(r)
		}
	}
	if len(p.voice) != 8 || p.extra != 0 {
		t.Fatal(p.voice, p.extra)
	}
}

func TestSwitchPrivateDiagnostics(t *testing.T) {
	p := progress{dir: t.TempDir()}
	p.notice("SWITCH_RESULT=GROUP2_ON,GROUP,3,3,2,2,0,OFFLINE")
	p.notice("SWITCH_RESULT=GROUP2_ON,GROUP,3,3,2,2,0,PRIVATE")
	p.notice("SWITCH_RESULT=devices/foo,3,3,2,2,0,OFFLINE")
	p.notice("GROUP2_ON_PARTIAL")
	b, err := os.ReadFile(filepath.Join(p.dir, "voice"))
	if err != nil || p.extra != 0 || string(b) != "VOICE 1 SWITCH_RESULT=GROUP2_ON,GROUP,3,3,2,2,0,OFFLINE\n" {
		t.Fatal(err, string(b), p.extra)
	}
	for _, s := range []string{"GROUP2_ON_PRIVATE", "GROUP0_ON_VERIFIED", "GROUP1_OFF_ALREADY", "GROUP1_ON_VERIFIED", "GROUP3_OFF_VERIFIED"} {
		p.notice(s)
	}
	b, err = os.ReadFile(filepath.Join(p.dir, "actions"))
	if err != nil || p.extra != 2 || strings.Contains(string(b), "PRIVATE") || strings.Contains(string(b), "GROUP0") ||
		!strings.Contains(string(b), "GROUP1_ON_VERIFIED") || !strings.Contains(string(b), "GROUP3_OFF_VERIFIED") {
		t.Fatal(err, string(b), p.extra)
	}
}
