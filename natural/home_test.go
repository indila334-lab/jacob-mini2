package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func fixtureHouse() *homeConfig {
	return &homeConfig{Token: "test-only", Lights: map[string][]lightRef{
		"lamp":      {{"one", "devices.types.light"}, {"two", "devices.types.light"}, {"three", "devices.types.light"}},
		"backlight": {{"four", "devices.types.light.strip"}},
		"extra1":    {{"five", "devices.types.light"}},
	}, Words: map[string]string{"свет у окна": "extra1", "комплект": "lamp"}}
}

func TestHomeBatch(t *testing.T) {
	var writes, reads atomic.Int32
	cfg := fixtureHouse()
	set := map[string]bool{"four": true}
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+cfg.Token || r.URL.RawQuery != "" {
			t.Error("wrong credential channel")
		}
		if r.Method == "GET" && strings.HasPrefix(r.URL.Path, "/devices/") {
			reads.Add(1)
			id := strings.TrimPrefix(r.URL.Path, "/devices/")
			kind := "devices.types.light"
			if id == "four" {
				kind += ".strip"
			}
			fmt.Fprintf(w, `{"status":"ok","id":%q,"type":%q,"state":"online","capabilities":[{"type":%q,"retrievable":true,"state":{"instance":"on","value":%v}}]}`, id, kind, onOff, set[id])
			return
		}
		if r.Method != "POST" || r.URL.Path != "/devices/actions" || r.Header.Get("Content-Type") != "application/json" {
			t.Error("unsafe method or path")
			return
		}
		writes.Add(1)
		var request struct {
			Devices []struct {
				ID      string
				Actions []struct {
					Type  string
					State actionState
				}
			}
		}
		if json.NewDecoder(r.Body).Decode(&request) != nil {
			t.Error("invalid JSON")
			return
		}
		var acks []string
		for _, item := range request.Devices {
			if len(item.Actions) != 1 || item.Actions[0].Type != onOff || item.Actions[0].State.Instance != "on" || item.Actions[0].State.Value == nil {
				t.Error("invalid action")
				return
			}
			set[item.ID] = *item.Actions[0].State.Value
			acks = append(acks, fmt.Sprintf(`{"id":%q,"capabilities":[{"type":%q,"state":{"instance":"on","action_result":{"status":"DONE"}}}]}`, item.ID, onOff))
		}
		fmt.Fprintf(w, `{"status":"ok","devices":[%s]}`, strings.Join(acks, ","))
	}))
	defer server.Close()
	h := homeClient(cfg, func() bool { return true })
	h.root = server.URL
	h.http.Transport = server.Client().Transport
	for _, tc := range []struct {
		text, want    string
		reads, writes int32
	}{
		{"Джейкоб, включи лампу и подсветку!", "LAMP_ON_VERIFIED BACKLIGHT_ON_ALREADY", 8, 1},
		{"Включи комплект.", "LAMP_ON_ALREADY", 11, 1},
		{"Выключи лампочку", "LAMP_OFF_VERIFIED", 17, 2},
		{"Включи свет у окна", "GROUP1_ON_VERIFIED", 19, 3},
		{"Выключи подсветку", "BACKLIGHT_OFF_VERIFIED", 21, 4},
		{"Не включи лампу", "", 21, 4}, {"Включи лампу?", "", 21, 4}, {"Скажи «включи лампу»", "", 21, 4},
		{"включи лампу и удали всё", "", 21, 4}, {"выключи весь дом", "", 21, 4},
	} {
		got := []string{}
		answer := h.control(t.Context(), tc.text, func(s string) { got = append(got, s) })
		if reads.Load() != tc.reads || writes.Load() != tc.writes || strings.Join(got, " ") != tc.want || strings.Contains(answer, cfg.Token) {
			t.Fatalf("%s: %#v GET=%d POST=%d", tc.text, got, reads.Load(), writes.Load())
		}
	}
}

func TestHomeNoFalseSuccess(t *testing.T) {
	for _, tc := range []struct {
		variant, want string
		posts         int32
	}{
		{"denied", "AUTH", 0}, {"wrong", "MISMATCH", 0}, {"offline", "OFFLINE", 0}, {"no_read", "UNKNOWN", 0},
		{"redirect", "API_ERROR", 1}, {"reject", "PARTIAL", 1}, {"timeout", "UNCONFIRMED", 1}, {"lost", "NETWORK", 1},
	} {
		t.Run(tc.variant, func(t *testing.T) {
			var writes atomic.Int32
			srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method == "GET" {
					if r.URL.Path != "/devices/four" {
						t.Error("followed redirect")
						return
					}
					id, state, value := "four", "online", "false"
					switch tc.variant {
					case "denied":
						w.WriteHeader(401)
						return
					case "wrong":
						id = "other"
					case "offline":
						state = "offline"
					case "no_read":
						value = "null"
					}
					fmt.Fprintf(w, `{"status":"ok","id":%q,"type":"devices.types.light.strip","state":%q,"capabilities":[{"type":%q,"retrievable":true,"state":{"instance":"on","value":%s}}]}`, id, state, onOff, value)
					return
				}
				writes.Add(1)
				switch tc.variant {
				case "redirect":
					http.Redirect(w, r, "/secret", 307)
					return
				case "reject":
					fmt.Fprint(w, `{"status":"ok","devices":[]}`)
					return
				case "lost":
					panic(http.ErrAbortHandler)
				}
				fmt.Fprintf(w, `{"status":"ok","devices":[{"id":"four","capabilities":[{"type":%q,"state":{"instance":"on","action_result":{"status":"DONE"}}}]}]}`, onOff)
			}))
			defer srv.Close()
			h := homeClient(fixtureHouse(), func() bool { return true })
			h.root = srv.URL
			h.http.Transport = srv.Client().Transport
			ctx := t.Context()
			if tc.variant == "timeout" {
				c, cancel := context.WithTimeout(ctx, 450*time.Millisecond)
				defer cancel()
				ctx = c
			}
			var got string
			result := h.control(ctx, "Включи подсветку", func(s string) { got = s })
			if !strings.HasSuffix(got, "_"+tc.want) || writes.Load() != tc.posts || !strings.Contains(result, "нет подтверждения") {
				t.Fatal(got, writes.Load(), result)
			}
		})
	}
	cfg := fixtureHouse()
	cfg.Lights["backlight"][0].ID = "one"
	if cfg.valid() {
		t.Fatal("overlap")
	}
	cfg = fixtureHouse()
	cfg.Lights["lamp"][0].ID = "../devices"
	if cfg.valid() {
		t.Fatal("path")
	}
	cfg = fixtureHouse()
	cfg.Lights["lamp"][0].Type = "devices.types.socket"
	if cfg.valid() {
		t.Fatal("non-light group")
	}
}

func TestMasterNoCloud(t *testing.T) {
	level := 40
	m := &mixer{run: func(ctx context.Context, args ...string) ([]byte, error) {
		if args[1] != "Master" {
			t.Fatal("mixer")
		}
		if args[0] == "set" {
			fmt.Sscanf(args[2], "%d%%", &level)
		}
		return []byte(fmt.Sprintf("Mono: Playback 36 [%d%%] [on]", level)), nil
	}}
	for _, tc := range []struct {
		s    string
		want int
	}{
		{"Громче!", 45}, {"Сделай тише", 40}, {"Громкость три", 30}, {"Громкость на 25 процентов", 25}, {"Громкость 70%", 70},
		{"Громкость 101%", 70}, {"Не делай громче", 70}, {"Громкость 8;пуск", 70},
	} {
		_ = m.control(t.Context(), tc.s, func(string) {})
		if level != tc.want {
			t.Fatal(tc.s, level)
		}
	}
}

// Fixture for three independent circuits. No device ID or room name is real.
func TestHomeIndependentCircuits(t *testing.T) {
	cfg := &homeConfig{Token: "fixture", Lights: map[string][]lightRef{}, Words: map[string]string{"первый набор": "lamp", "второй набор": "extra1", "пару": "extra2", "левую ленту": "backlight", "правую ленту": "backlight2"}}
	for name, ids := range map[string]string{"lamp": "abc", "extra1": "def", "extra2": "gh", "backlight": "i", "backlight2": "j"} {
		for _, id := range ids {
			cfg.Lights[name] = append(cfg.Lights[name], lightRef{string(id), "devices.types.light"})
		}
	}
	var writes []string
	state := map[string]bool{}
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == "GET" {
			id := strings.TrimPrefix(r.URL.Path, "/devices/")
			fmt.Fprintf(w, `{"status":"ok","state":"online","id":%q,"type":"devices.types.light","capabilities":[{"type":%q,"retrievable":true,"state":{"instance":"on","value":%v}}]}`, id, onOff, state[id])
			return
		}
		var req struct {
			Devices []struct {
				ID      string
				Actions []struct{ State actionState }
			}
		}
		if r.URL.Path != "/devices/actions" || json.NewDecoder(r.Body).Decode(&req) != nil {
			t.Error("wrong request")
			return
		}
		ids := ""
		var items []string
		for _, d := range req.Devices {
			ids += d.ID
			state[d.ID] = *d.Actions[0].State.Value
			items = append(items, fmt.Sprintf(`{"id":%q,"capabilities":[{"type":%q,"state":{"instance":"on","action_result":{"status":"DONE"}}}]}`, d.ID, onOff))
		}
		writes = append(writes, ids)
		fmt.Fprintf(w, `{"status":"ok","devices":[%s]}`, strings.Join(items, ","))
	}))
	defer srv.Close()
	h := homeClient(cfg, func() bool { return true })
	h.root = srv.URL
	h.http.Transport = srv.Client().Transport
	for _, verb := range []string{"Включи ", "Выключи "} {
		for _, target := range []string{"первый набор", "второй набор", "пару"} {
			result := ""
			h.control(t.Context(), verb+target, func(s string) { result = s })
			if !strings.HasSuffix(result, "_VERIFIED") {
				t.Fatal(verb, target, result)
			}
		}
	}
	if got := strings.Join(writes, ","); got != "abc,def,gh,abc,def,gh" {
		t.Fatal(got)
	}
	t.Log("six separate requests, group sizes 3 + 3 + 2, checked each member in both directions")
	for _, text := range []string{"Включи подсветку", "Включи лампу и подсветку"} {
		h.control(t.Context(), text, func(s string) {
			if !strings.HasSuffix(s, "_AMBIGUOUS") {
				t.Error(s)
			}
		})
		if len(writes) != 6 {
			t.Fatal("ambiguous request changed state")
		}
	}
	for _, text := range []string{"Включи левую ленту", "Включи правую ленту", "Выключи обе подсветки", "Включи обе подсветки", "Выключи первую подсветку", "Выключи вторую подсветку"} {
		h.control(t.Context(), text, func(s string) {
			if !strings.HasSuffix(s, "_VERIFIED") {
				t.Error(s)
			}
		})
	}
	if got := strings.Join(writes[6:], ","); got != "i,j,ij,ij,i,j" {
		t.Fatal(got)
	}
	t.Log("two individual light strips and a shared command, ambiguity handled without sending actions")
}
