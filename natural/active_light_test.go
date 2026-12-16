package main

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
)

func TestActiveLightAddress(t *testing.T) {
	for _, prefix := range []string{"", "Жейков, ", "Жейкоб, ", "Джейков ", "Джейкоб, ", "Дружище, ", "Солнышко, ", "Эй, "} {
		if got := switchRequest(prefix + "выключи белого кота."); got != "выключи белого кота" {
			t.Errorf("%q => %q", prefix, got)
		}
	}
	for _, prefix := range []string{"Не, ", "Не ", "Скажи, ", "Повтори, ", "Если, ", "Например, ", "Он сказал, ", "Джейкоб, не ", "Скажи ему, ", "Напиши, ", "Дружище, не ", "Дружище, скажи, "} {
		if names, _ := lightRequest(prefix + "выключи вторую подсветку."); len(names) > 0 {
			t.Errorf("unsafe prefix %q", prefix)
		}
	}
	cfg := fixtureHouse()
	cfg.Lights["backlight2"] = []lightRef{{"a", "devices.types.light"}}
	cfg.Words["белого кота"] = "backlight2"
	h := homeClient(cfg, func() bool { return true })
	f := &switchFixture{t: t, mode: "single", allowed: true, on: true}
	h.root = "https://test.invalid"
	h.http = &http.Client{Transport: f}
	var tag string
	notice := func(s string) { tag = s }
	if answer := h.control(t.Context(), "Выключу вторую подсветку.", notice); !strings.Contains(answer, "Уточни") || f.reads+f.posts != 0 {
		t.Fatal(answer, f)
	}
	if answer := h.control(t.Context(), "Теперь займись второй.", notice); tag != "LIGHT_CLARIFY" || !strings.Contains(answer, "Уточни") || f.reads+f.posts != 0 {
		t.Fatal(answer, tag, f)
	}
	if answer := h.control(t.Context(), "Я прошу выключить.", notice); tag != "LIGHT_CLARIFY" || !strings.Contains(answer, "Какой") || f.reads+f.posts != 0 {
		t.Fatal(answer, tag, f)
	}
	if switchRequest("Я прошу выключить вторую подсветку.") != "выключи вторую подсветку" {
		t.Fatal("direct request")
	}
	if res := h.control(t.Context(), "Жейков, выключи белого кота.", notice); res != "Выключил вторую подсветку." {
		t.Fatal(res)
	}
	if f.on || f.posts != 1 || tag != "BACKLIGHT2_OFF_VERIFIED" {
		t.Fatal(tag, f)
	}
}

// Model a group whose GET endpoints stay online and report off even after
// the provider explicitly rejected the last request as unreachable.
type staleGroup struct {
	t                          *testing.T
	writes, checks             int
	recover, changed, firstOff bool
}

func (s *staleGroup) RoundTrip(req *http.Request) (*http.Response, error) {
	path := req.URL.Path
	body := ""
	switch {
	case req.Method == "GET" && strings.HasPrefix(path, "/devices/"):
		body = fmt.Sprintf(`{"status":"ok","id":%q,"state":"online","type":"devices.types.light","groups":["g"],"capabilities":[{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":false}}]}`, strings.TrimPrefix(path, "/devices/"))
	case req.Method == "GET" && path == "/groups/g":
		s.checks++
		last := "c"
		if s.changed {
			last = "x"
		}
		body = fmt.Sprintf(`{"status":"ok","id":"g","type":"devices.types.light","state":"online","devices":[{"type":"devices.types.light","id":"a"},{"type":"devices.types.light","id":"b"},{"type":"devices.types.light","id":%q}],"capabilities":[{"type":"devices.capabilities.on_off"}]}`, last)
	case req.Method == "POST" && path == "/groups/g/actions":
		s.writes++
		data, _ := io.ReadAll(req.Body)
		if !strings.Contains(string(data), fmt.Sprintf(`"value":%v`, s.writes == 1 && !s.firstOff)) {
			s.t.Fatal("wrong direction")
		}
		ack := `{"status":"ERROR","error_code":"DEVICE_UNREACHABLE"}`
		if s.recover {
			ack = `{"status":"DONE"}`
		}
		var replies []string
		for _, id := range []string{"a", "b", "c"} {
			replies = append(replies, fmt.Sprintf(`{"id":%q,"capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":%s}}]}`, id, ack))
		}
		body = `{"status":"ok","devices":[` + strings.Join(replies, ",") + `]}`
	default:
		s.t.Fatal("unexpected route", path)
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(body)), Header: http.Header{}}, nil
}

func TestActiveLightStaleGroup(t *testing.T) {
	for _, mode := range []string{"still unreachable", "recovered", "changed"} {
		t.Run(mode, func(t *testing.T) {
			cfg := fixtureHouse()
			cfg.Lights["extra1"] = []lightRef{{"a", "devices.types.light"}, {"b", "devices.types.light"}, {"c", "devices.types.light"}}
			f := &staleGroup{t: t}
			h := homeClient(cfg, func() bool { return true })
			h.root = "https://test.invalid"
			h.http = &http.Client{Transport: f}
			var tag string
			ask := func(verb string) string {
				return h.control(t.Context(), verb+" свет у окна", func(v string) { tag = v })
			}
			if res := ask("Включи"); tag != "GROUP1_ON_PARTIAL" || !strings.Contains(res, "недоступ") || f.writes != 1 {
				t.Fatal(tag, res)
			}
			f.changed = mode == "changed"
			f.recover = mode == "recovered"
			res := ask("Выключи")
			expected, writes := "GROUP1_OFF_PARTIAL", 2
			if f.recover {
				expected = "GROUP1_OFF_ACKNOWLEDGED"
			}
			if f.changed {
				expected = "GROUP1_OFF_GROUP_CHANGED"
				writes = 1
			}
			if tag != expected || f.writes != writes || f.checks != 2 || strings.Contains(res, "уже") {
				t.Fatal(tag, res, f)
			}

		})
	}
}

func TestActiveLightFirstRequestMatchesStaleReading(t *testing.T) {
	cfg := fixtureHouse()
	cfg.Lights["extra1"] = []lightRef{{"a", "devices.types.light"}, {"b", "devices.types.light"}, {"c", "devices.types.light"}}
	f := &staleGroup{t: t, firstOff: true, recover: true}
	h := homeClient(cfg, func() bool { return true })
	h.root = "https://test.invalid"
	h.http = &http.Client{Transport: f}
	p := progress{dir: t.TempDir()}
	res := h.control(t.Context(), "Выключи свет у окна", p.notice)
	if f.writes != 1 || f.checks != 1 || p.extra != 0 || len(p.actions) != 1 || !strings.HasSuffix(p.actions[0], "GROUP1_OFF_ACKNOWLEDGED") || strings.Contains(res, "уже") {
		t.Fatal(res, p.actions, f)
	}
}

type lightWire struct {
	*mockWire
	results []string
}

func (w *lightWire) report(_ context.Context, _ event, s string) (bool, error) {
	w.results = append(w.results, s)
	return s != "", nil
}

func TestActiveLightNoPreviousStripOnSharedLink(t *testing.T) {
	wire := &lightWire{mockWire: &mockWire{events: make(chan event, 8)}}
	audio := makePacket(t)
	plays := 0
	var notes []string
	e := engine{session: wire, allowed: func() bool { return true }, notice: func(s string) { notes = append(notes, s) },
		speaker: func(context.Context) (player, error) { plays++; return &sink{}, nil },
		local: func(_ context.Context, text string) string {
			return map[string]string{"a": "Выключил первую подсветку.", "b": "Включил вторую подсветку."}[text]
		}}
	for i, tc := range []struct {
		q, line string
		err     error
	}{
		{"a", "Первая подсветка выключена.", nil},
		{"b", "Первая подсветка выключена.", errLocal},
		{"b", "Вторая подсветка включена.", nil},
		{"c", "Я слушаю.", nil},
	} {
		for _, ev := range []event{{Type: "stt", Text: tc.q}, {Type: "mcp"}, {Type: "tts", State: "start"}, {Type: "tts", State: "sentence_start", Text: tc.line}, {audio: audio}, {Type: "tts", State: "stop"}} {
			wire.events <- ev
		}
		if _, err := e.reply(t.Context()); err != tc.err {
			t.Fatal(i, err, notes)
		}
	}
	if plays != 3 || len(wire.results) != 4 || wire.results[0] == wire.results[1] || wire.results[1] != "Включил вторую подсветку." || wire.results[3] != "" || strings.Count(strings.Join(notes, " "), "STRIP_REPLY_MISMATCH") != 1 {
		t.Fatal(wire.results, plays, notes)
	}
	if !conflictsWithStrip(wire.results[1], "Свет уже выключен.") || conflictsWithStrip(wire.results[1], "Включил свет.") {
		t.Fatal("wrong state check")
	}
	if conflictsWithStrip(wire.results[0]+" "+wire.results[1], "Вторая подсветка включена.") || !conflictsWithStrip(wire.results[0], "Подсветка номер 2 выключена.") {
		t.Fatal("wrong ordinal check")
	}
}
