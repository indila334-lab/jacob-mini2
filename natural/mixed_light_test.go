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
)

// GET /v1.0/devices/{device_id} can combine on/off (bool) with a number,
// string or object. See Yandex's platform-device-info example, 100 and 3400.
func TestLightMixedCapabilities(t *testing.T) {
	var writes, reads atomic.Int32
	var state atomic.Bool
	server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == "GET" && r.URL.Path == "/devices/four" {
			reads.Add(1)
			fmt.Fprintf(w, `{"status":"ok","state":"online","id":"four","type":"devices.types.light.strip","capabilities":[
                {"type":"devices.capabilities.range","retrievable":true,"state":{"instance":"brightness","value":100}},
                {"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":%v}},
                {"type":"devices.capabilities.color_setting","retrievable":true,"state":{"instance":"temperature_k","value":3400}},
                {"type":"devices.capabilities.mode","state":{"instance":"mode","value":"night"}},
                {"type":"devices.capabilities.color_setting","state":{"instance":"hsv","value":{"h":30,"s":100,"v":70}}},
                {"type":"devices.capabilities.range","state":null}]}`, state.Load())
			return
		}
		var body struct {
			Devices []struct {
				ID      string
				Actions []struct {
					Type  string
					State actionState
				}
			}
		}
		if r.Method != "POST" || r.URL.Path != "/devices/actions" || json.NewDecoder(r.Body).Decode(&body) != nil ||
			len(body.Devices) != 1 || body.Devices[0].ID != "four" || len(body.Devices[0].Actions) != 1 {
			t.Error("unexpected action")
			w.WriteHeader(400)
			return
		}
		action := body.Devices[0].Actions[0]
		if action.Type != onOff || action.State.Instance != "on" || action.State.Value == nil {
			t.Error("non-switch change")
			w.WriteHeader(400)
			return
		}
		state.Store(*action.State.Value)
		writes.Add(1)
		fmt.Fprint(w, `{"status":"ok","devices":[{"id":"four","capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":{"status":"DONE"}}}]}]}`)
	}))
	defer server.Close()
	h := homeClient(fixtureHouse(), func() bool { return true })
	h.root, h.http = server.URL, server.Client()
	for _, v := range []struct {
		word, marker  string
		written, read int32
	}{
		{"Включи первую подсветку.", "BACKLIGHT_ON_VERIFIED", 1, 2},
		{"Включи первую подсветку", "BACKLIGHT_ON_ALREADY", 1, 3},
		{"Выключи первую подсветку", "BACKLIGHT_OFF_VERIFIED", 2, 5},
	} {
		var marker string
		receipt := h.control(t.Context(), v.word, func(s string) { marker = s })
		if marker != v.marker || writes.Load() != v.written || reads.Load() != v.read || strings.Contains(receipt, "нет подтверждения") {
			t.Fatalf("got %s GET=%d POST=%d", marker, reads.Load(), writes.Load())
		}
	}
}

func TestMixedLightRequiresUnambiguousBoolean(t *testing.T) {
	for _, v := range []string{"null", "1", `"false"`, `{}`, `false}},{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":false`} {
		t.Run(v, func(t *testing.T) {
			server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "GET" {
					t.Error("ambiguous state triggered a write")
				}
				fmt.Fprintf(w, `{"status":"ok","id":"four","state":"online","type":"devices.types.light.strip","capabilities":[{"type":"devices.capabilities.range","state":{"instance":"brightness","value":0}},{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":%s}}]}`, v)
			}))
			defer server.Close()
			h := homeClient(fixtureHouse(), func() bool { return true })
			h.root, h.http = server.URL, server.Client()
			var marker string
			h.control(context.Background(), "Включи первую подсветку", func(s string) { marker = s })
			if marker != "BACKLIGHT_ON_UNKNOWN" {
				t.Fatal(marker)
			}
		})
	}
}

func TestAskWhichLightUnlessExplicitlyBound(t *testing.T) {
	cfg := fixtureHouse()
	requests := 0
	h := homeClient(cfg, func() bool { requests++; return false })
	for _, text := range []string{"Включи свет", "Джейкоб, выключи свет, пожалуйста."} {
		var got string
		receipt := h.control(t.Context(), text, func(s string) { got = s })
		if !strings.HasSuffix(got, "_AMBIGUOUS") || !strings.Contains(receipt, "Уточни") || requests != 0 {
			t.Fatal("unbound room", got, requests, receipt)
		}
	}
	cfg.Words["свет"] = "extra1"
	if !cfg.valid() {
		t.Fatal("existing explicit mapping rejected")
	}
	var got string
	h.control(t.Context(), "Включи свет", func(s string) { got = s })
	if requests != 1 || got != "GROUP1_ON_BLOCKED" {
		t.Fatal("explicit choice ignored", got, requests)
	}
}

func TestLightErrorPhaseDoesNotRetry(t *testing.T) {
	for _, tc := range []struct {
		phase, code string
		expected    int32
	}{
		{"initial", "BACKLIGHT_ON_AUTH", 1},
		{"write", "BACKLIGHT_ON_ACTION_AUTH", 2},
		{"readback", "BACKLIGHT_ON_CHECK_AUTH", 3},
	} {
		t.Run(tc.phase, func(t *testing.T) {
			var calls atomic.Int32
			server := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				i := calls.Add(1)
				if (i == 2) != (r.Method == "POST") {
					t.Error("unexpected request order")
				}
				if i == tc.expected {
					http.Error(w, "private error body", http.StatusForbidden)
				} else if i == 1 {
					fmt.Fprint(w, `{"status":"ok","id":"four","state":"online","type":"devices.types.light.strip","capabilities":[{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":false}}]}`)
				} else {
					fmt.Fprint(w, `{"status":"ok","devices":[{"id":"four","capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":{"status":"DONE"}}}]}]}`)
				}
			}))
			defer server.Close()
			h := homeClient(fixtureHouse(), func() bool { return true })
			h.root, h.http = server.URL, server.Client()
			var marker string
			report := h.control(t.Context(), "Включи первую подсветку", func(s string) { marker = s })
			if marker != tc.code || calls.Load() != tc.expected || strings.Contains(report, "private") || !strings.Contains(report, "отклонил доступ") {
				t.Fatal(marker, report, calls.Load())
			}
		})
	}
}
