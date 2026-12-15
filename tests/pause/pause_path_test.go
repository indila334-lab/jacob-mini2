package main

// Exercise the published owner's sequence locally. No sound card, buttons,
// Internet, personal settings or physical lamps. STT and TTS are scripted.
import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

type pauseLights struct {
	reads, writes int
	on            bool
}

func (p *pauseLights) RoundTrip(r *http.Request) (*http.Response, error) {
	var s string
	switch {
	case r.Method == "GET" && r.URL.Path == "/devices/a":
		p.reads++
		s = fmt.Sprintf(`{"status":"ok","state":"online","id":"a","type":"devices.types.light.strip","capabilities":[{"type":"devices.capabilities.range","state":{"instance":"brightness","value":79}},{"type":"devices.capabilities.on_off","retrievable":true,"state":{"instance":"on","value":%v}}]}`, p.on)
	case r.Method == "POST" && r.URL.Path == "/devices/actions":
		defer r.Body.Close()
		var dto struct {
			Devices []struct {
				ID      string
				Actions []struct {
					Type  string
					State actionState
				}
			}
		}
		if json.NewDecoder(r.Body).Decode(&dto) != nil || len(dto.Devices) != 1 || dto.Devices[0].ID != "a" || len(dto.Devices[0].Actions) != 1 {
			return nil, fmt.Errorf("wrong target")
		}
		act := dto.Devices[0].Actions[0]
		if act.Type != onOff || act.State.Instance != "on" || act.State.Value == nil || *act.State.Value == p.on {
			return nil, fmt.Errorf("invalid action")
		}
		p.on = *act.State.Value
		p.writes++
		s = `{"status":"ok","devices":[{"id":"a","capabilities":[{"type":"devices.capabilities.on_off","state":{"instance":"on","action_result":{"status":"DONE"}}}]}]}`
	default:
		return nil, fmt.Errorf("unexpected endpoint")
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(s)), Header: http.Header{}}, nil
}

type pauseWire struct {
	*probeWire
	t        *testing.T
	active   *roomSource
	duration int
}

func (w *pauseWire) Stop(context.Context) error {
	w.stops++
	n := w.active.sent
	if n < w.duration || n > w.duration+40 || len(w.seen) != n || !reflect.DeepEqual(w.active.frames[:n], w.seen) {
		w.t.Fatalf("turn %d speech=%d sent=%d consumed=%d", w.stops, w.duration, len(w.seen), n)
	}
	w.seen = nil
	texts := []string{"Сирень. Какое слово я сказала первым?", "Включи первую подсветку.", "Выключи первую подсветку.", "Джейкоб, закончили."}
	w.events <- event{Type: "stt", Text: texts[w.stops-1]}
	if w.stops < 4 {
		w.events <- event{Type: "tts", State: "start"}
		w.events <- event{audio: w.audio}
		w.events <- event{Type: "tts", State: "stop"}
	}
	return nil
}

func TestPauseOwnerPath(t *testing.T) {
	dir := os.Getenv("JACOB_PAUSE_SCRIPT")
	if dir == "" {
		t.Skip("requires external synthetic speech")
	}
	for _, voice := range []string{"irina", "denis", "ruslan", "dmitri"} {
		t.Run(voice, func(t *testing.T) {
			wire := &pauseWire{probeWire: &probeWire{mockWire: &mockWire{events: make(chan event, 8), audio: makePacket(t)}}, t: t}
			frames := func(i int, lead int) ([]frame, int) {
				samples := readSpeech(t, filepath.Join(dir, fmt.Sprintf("%s%d.s16", voice, i)), 1)
				return roomFrames(samples, lead, 50, "correlated", 160), (len(samples) + 959) / 960
			}
			wake, _ := frames(0, 12)
			src := &roomSource{&firstWord{frames: wake}, false}
			var log []string
			var mic bool
			var q, dials, drains int
			e := engine{allowed: func() bool { return true }, checkFirst: true, notice: func(s string) { log = append(log, s) }}
			e.mic = func(context.Context, bool) (capture, error) { return src, nil }
			e.wake = func(c context.Context) error { return e.localOnly(c, newKeyword(), func() bool { return false }, true) }
			e.question = func(_ context.Context, cue cueMode) (capture, error) {
				if !src.released || (wire.active != nil && !wire.active.released) || q >= 4 || (q == 0) != (cue == firstCue) || cue == quietRetry {
					t.Fatalf("bad acquisition %d %v", q, log)
				}
				q++
				f, n := frames(q, 0)
				for j, tail := range ringTail(q == 1, 60, 8) {
					for k, v := range tail {
						f[j][k] += v
					}
				}
				wire.active = &roomSource{&firstWord{frames: f}, true}
				wire.duration = n
				return wire.active, nil
			}
			e.connect = func(context.Context) (link, error) {
				dials++
				if q != 1 {
					t.Fatal("unexpected dial")
				}
				return wire, nil
			}
			e.speaker = func(context.Context) (player, error) {
				if !wire.active.released || q != 1 {
					t.Fatal("capture conflict or unsupported spoken confirmation")
				}
				return &checkPlayer{t, &mic, &drains, false}, nil
			}
			lights := &pauseLights{}
			cfg := &homeConfig{Token: "offline", Lights: map[string][]lightRef{"backlight": {{"a", "devices.types.light.strip"}}, "backlight2": {{"b", "devices.types.light.strip"}}}}
			for i, n := range []int{3, 3, 2} {
				role := fmt.Sprint("extra", i+1)
				for j := range n {
					cfg.Lights[role] = append(cfg.Lights[role], lightRef{fmt.Sprintf("g%d%d", i, j), "devices.types.light"})
				}
			}
			h := homeClient(cfg, e.allowed)
			h.root = "https://invalid.invalid"
			h.http = &http.Client{Transport: lights}
			e.local = func(c context.Context, x string) string { return h.control(c, x, e.notice) }
			turns, err := e.conversation(t.Context())
			text := strings.Join(log, " ")
			t.Log(text)
			if turns != 1 || err != nil || !src.released || wire.active == nil || !wire.active.released || wire.stops != 4 || dials != 1 || drains != 1 || lights.on || lights.reads != 4 || lights.writes != 2 {
				t.Fatalf("turns=%d err=%v dials=%d stops=%d lights=%+v", turns, err, dials, wire.stops, lights)
			}
			for key, want := range map[string]int{" NAME ": 1, "END_BUTTON": 0, "END_PAUSE": 4, "PROBE_MATCH": 1, "LINK_REUSED": 3, "BACKLIGHT_ON_VERIFIED": 1, "BACKLIGHT_OFF_VERIFIED": 1, "FINISH_COMMAND": 1, "LOCAL_COMPLETED": 2} {
				if strings.Count(text, key) != want {
					t.Fatal(key, want)
				}
			}
		})
	}
}
