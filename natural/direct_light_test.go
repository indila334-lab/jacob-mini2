package main

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
)

type directFixture struct {
	*switchFixture
	want int
}

func (s *directFixture) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.Method == "POST" {
		var body struct {
			Devices []struct {
				ID      string
				Actions []struct {
					Type  string
					State actionState
				}
			}
		}
		if req.URL.Path != "/devices/actions" || json.NewDecoder(req.Body).Decode(&body) != nil || len(body.Devices) != s.want || s.groupReads != 1 || s.posts != 0 {
			s.t.Fatal("route, target count or replay")
		}
		for i, d := range body.Devices {
			if d.ID != []string{"a", "b"}[i] || len(d.Actions) != 1 || d.Actions[0].Type != onOff || d.Actions[0].State.Instance != "on" || d.Actions[0].State.Value == nil || !*d.Actions[0].State.Value {
				s.t.Fatal("wrong change")
			}
		}
		b, _ := json.Marshal(body)
		req.Body = io.NopCloser(bytes.NewReader(b))
		s.mode = "devices" + s.mode
	}
	return s.switchFixture.RoundTrip(req)
}

func TestDirectLightCommand(t *testing.T) {
	for _, tc := range []struct {
		mode, tag string
		posts     int
	}{
		{"", "VERIFIED", 1}, {"-error", "PARTIAL", 1}, {"changed", "GROUP_CHANGED", 0}, {"mute", "ACTION_BLOCKED", 0},
	} {
		cfg := fixtureHouse()
		cfg.DirectLights = true
		cfg.Lights["extra3"] = []lightRef{{"a", "devices.types.light"}, {"b", "devices.types.light"}}
		cfg.Words["свет в коридоре"] = "extra3"
		f := &directFixture{&switchFixture{t: t, mode: tc.mode, allowed: true}, 2}
		h := homeClient(cfg, func() bool { return f.allowed })
		h.http.Transport = f
		h.root = "https://test.invalid"
		var trace, tag string
		h.observe = func(v string) { trace = v }
		h.control(t.Context(), "Включи свет в коридоре.", func(s string) { tag = s })
		if tag != "GROUP3_ON_"+tc.tag || f.posts != tc.posts || f.groupReads != 1 || tc.posts > 0 && !strings.HasPrefix(trace, "SWITCH_RESULT=GROUP3_ON,DEVICES,2,2,") {
			t.Fatal(tag, trace, f)
		}
	}
}
func TestDirectLightReadAndClarify(t *testing.T) {
	cfg := fixtureHouse()
	cfg.Lights["backlight"] = []lightRef{{"a", "devices.types.light"}}
	cfg.Lights["backlight2"] = []lightRef{{"b", "devices.types.light"}}
	f := &switchFixture{t: t, allowed: true}
	h := homeClient(cfg, func() bool { return true })
	h.root = "https://test.invalid"
	h.http.Transport = f
	var tag string
	notice := func(s string) { tag = s }
	for _, q := range []string{"И первую подсветку", "И вторую подсветку."} {
		if s := h.control(t.Context(), q, notice); tag != "LIGHT_CLARIFY" || !strings.Contains(s, "Уточни") || f.posts+f.reads != 0 {
			t.Fatal(s, tag)
		}
	}
	res := h.control(t.Context(), "А подсветку видишь первую, вторую?", notice)
	if tag != "LIGHT_READ_ONLY" || !strings.Contains(res, "Первая подсветка выключена") || !strings.Contains(res, "Вторая подсветка выключена") || f.posts != 0 || f.reads != 2 {
		t.Fatal(res, tag)
	}
}
func TestDirectLightFinish(t *testing.T) {
	for _, s := range []string{"Чайков закончили.", "Жейков, закончили!", "Заверши разговор", "Закончи разговор, спасибо."} {
		if !finishCommand(s) {
			t.Fatal(s)
		}
	}
	for _, s := range []string{"Какой? Чтоб мы закончили?", "Мы закончили", "Не заверши разговор", "Джейкоб, закончили?", "Скажи заверши разговор", "Закончили"} {
		if finishCommand(s) {
			t.Fatal(s)
		}
	}
}
