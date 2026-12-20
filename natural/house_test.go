package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"google.golang.org/protobuf/encoding/protowire"
)

// In-memory Yandex transport. Check every ID against the fixture independently
// of the route parser. No microphone, accounts or Internet are used.
type houseBench struct {
	t      *testing.T
	cfg    *homeConfig
	status map[string]bool
	posts  []string
	fault  string
	active bool
}

func houseFixture(t *testing.T) (*homeAPI, *houseBench) {
	cfg := &homeConfig{Token: "fixture", Lights: map[string][]lightRef{}, Words: map[string]string{
		"люстра": "extra1", "кухня": "extra2", "коридор": "extra3", "верхнюю ленту": "backlight", "нижнюю ленту": "backlight2"}}
	b := &houseBench{t: t, cfg: cfg, status: map[string]bool{}, active: true}
	for role, n := range map[string]int{"extra1": 3, "extra2": 3, "extra3": 2, "backlight": 1, "backlight2": 1} {
		for i := 0; i < n; i++ {
			id := fmt.Sprintf("%s-%d", role, i)
			cfg.Lights[role] = append(cfg.Lights[role], lightRef{id, "devices.types.light"})
			b.status[id] = false
		}
	}
	if !houseMap(cfg) {
		t.Fatal("valid selection rejected")
	}
	h := homeClient(cfg, func() bool { return b.active })
	h.root = "https://test.invalid"
	h.http.Transport = b
	return h, b
}

func (b *houseBench) RoundTrip(req *http.Request) (*http.Response, error) {
	if req.URL.Host != "test.invalid" || !b.active {
		b.t.Fatal("unsafe request")
	}
	path := req.URL.Path
	var payload string
	switch {
	case req.Method == "GET" && strings.HasPrefix(path, "/devices/"):
		id := strings.TrimPrefix(path, "/devices/")
		value, ok := b.status[id]
		if !ok {
			b.t.Fatal("unexpected ID")
		}
		role, _, _ := strings.Cut(id, "-")
		payload = fmt.Sprintf(`{"status":"ok","id":%q,"type":"devices.types.light","state":"online","groups":[%q],"capabilities":[{"type":%q,"retrievable":true,"state":{"instance":"on","value":%v}}]}`, id, role, onOff, value)
	case req.Method == "GET" && strings.HasPrefix(path, "/groups/"):
		role := strings.TrimPrefix(path, "/groups/")
		refs := b.cfg.Lights[role]
		if len(refs) < 2 {
			b.t.Fatal("unexpected group")
		}
		if b.fault == "changed" {
			refs = refs[1:]
		}
		if b.fault == "mute" {
			b.active = false
		}
		devices, _ := json.Marshal(refs)
		payload = fmt.Sprintf(`{"status":"ok","id":%q,"type":"devices.types.light","state":"online","devices":%s,"capabilities":[{"type":%q}]}`, role, devices, onOff)
	case req.Method == "POST":
		defer req.Body.Close()
		type act struct {
			Type  string
			State actionState
		}
		var body struct {
			Actions []act
			Devices []struct {
				ID      string
				Actions []act
			}
		}
		if json.NewDecoder(req.Body).Decode(&body) != nil {
			b.t.Fatal("bad body")
		}
		ids := []string{}
		targets := map[string]bool{}
		add := func(id string, actions []act) {
			if _, ok := b.status[id]; !ok {
				b.t.Fatal("unknown light")
			}
			if _, ok := targets[id]; ok || len(actions) != 1 || actions[0].Type != onOff || actions[0].State.Instance != "on" || actions[0].State.Value == nil {
				b.t.Fatal("wrong action")
			}
			targets[id] = *actions[0].State.Value
			ids = append(ids, id)
		}
		if path == "/devices/actions" && len(body.Actions) == 0 {
			for _, d := range body.Devices {
				add(d.ID, d.Actions)
			}
		} else if strings.HasPrefix(path, "/groups/") && strings.HasSuffix(path, "/actions") && len(body.Devices) == 0 {
			for _, ref := range b.cfg.Lights[strings.Split(path, "/")[2]] {
				add(ref.ID, body.Actions)
			}
		}
		if len(ids) == 0 {
			b.t.Fatal("no targets")
		}
		b.posts = append(b.posts, path)
		if b.fault == "lost" {
			return nil, io.ErrUnexpectedEOF
		}
		replies := []string{}
		for i, id := range ids {
			result := `{"status":"DONE"}`
			if b.fault == "partial" && i == 1 {
				result = `{"status":"ERROR","error_code":"DEVICE_UNREACHABLE","error_message":"PRIVATE"}`
			} else if b.fault != "stale" {
				b.status[id] = targets[id]
			}
			replies = append(replies, fmt.Sprintf(`{"id":%q,"capabilities":[{"type":%q,"state":{"instance":"on","action_result":%s}}]}`, id, onOff, result))
		}
		payload = `{"status":"ok","devices":[` + strings.Join(replies, ",") + `]}`
	default:
		b.t.Fatal(path)
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(payload)), Header: http.Header{}}, nil
}

func TestHouseVoice(t *testing.T) {
	api, b := houseFixture(t)
	s := &houseState{Rows: map[string]houseRow{}}
	phrases := []string{"Включи свет в коридоре.", "Выключи коридор!", "Включи люстру.", "Выключи люстру.", "Включи свет на кухне.", "Выключи свет на кухню.", "Включи первую подсветку.", "Выключи первую подсветку.", "Включи вторую подсветку.", "Выключи вторую подсветку.", "Заверши разговор."}
	wakes, opens := 0, 0
	released := true
	e := &engine{allowed: api.allowed, notice: s.notify, wake: func(context.Context) error { wakes++; return nil },
		question: func(context.Context, cueMode) (capture, error) {
			if !released || opens >= len(phrases) {
				t.Fatal("wrong number of questions", opens)
			}
			released = false
			return &taggedMic{&simulatedMic{frames: 3, released: &released}, 2000}, nil
		},
		connect: func(context.Context) (link, error) {
			utterance := phrases[opens]
			opens++
			w := &taggedLink{mockWire: &mockWire{events: make(chan event, 4)}}
			events := []event{{Type: "stt", Text: utterance}, {Type: "stt", Text: "Включи весь свет"}}
			return &benchRequestWire{interruptedReply: &interruptedReply{w, events, false}}, nil
		}}
	l := houseLoop{s, e, api, func(context.Context, bool, bool) bool { return true }}
	if end := l.run(t.Context()); end != "FINISH" || wakes != 1 || !released || len(b.posts) != 10 || s.Turns != 10 || len(s.Rows) != 10 || s.Missed != 0 {
		t.Fatal(end, wakes, s.Turns, b.posts, s.Missed)
	}
	for i, role := range []string{"extra3", "extra1", "extra2", "backlight", "backlight2"} {
		for j, on := range []bool{true, false} {
			row := s.Rows[lightSubject([]string{role}, on)]
			path := "/devices/actions"
			if i < 3 {
				path = "/groups/" + role + "/actions"
			}
			if b.posts[2*i+j] != path || row.Turn != 2*i+j+1 || !row.complete() || row.Before != strings.Repeat(stateDigit(!on), houseCounts[role]) {
				t.Fatal(row)
			}
		}
	}
}

func TestHouseScope(t *testing.T) {
	h, b := houseFixture(t)
	for _, q := range []string{"Если уйду, включи люстру", "Не включи свет в коридоре", "Включи свет", "Выключи", "Включи люстру или кухню", "Я сказал включи люстру", "Включи люстру?", "Выключи подсветку", "Включи люстру и выключи коридор", "Включи всё", "А лампы включены?"} {
		if roles, _ := houseIntent(h.cfg, q); len(roles) != 0 {
			t.Fatal(q)
		}
	}
	for q, role := range map[string]string{"Можешь включить свет в коридоре?": "extra3", "Жейков, включи верхнюю ленту": "backlight", "Включи нижнюю ленту": "backlight2", "Включи подсветку номер 2": "backlight2", "Зажги свет на кухне": "extra2", "Джейкоб, включи люстру": "extra1"} {
		if roles, v := houseIntent(h.cfg, q); len(roles) != 1 || roles[0] != role || !v {
			t.Fatal(q, roles)
		}
	}
	for i, q := range []string{"Включи обе подсветки", "Выключи обе подсветки", "Включи весь свет", "Выключи весь свет"} {
		roles, on := houseIntent(h.cfg, q)
		rows := h.houseChange(t.Context(), roles, on)
		if len(rows) != []int{2, 2, 5, 5}[i] || len(b.posts) != i+1 || b.posts[i] != "/devices/actions" {
			t.Fatal(rows, b.posts)
		}
		for _, row := range rows {
			if !row.complete() || row.On != (i%2 == 0) || row.After == row.Before {
				t.Fatal(row)
			}
		}
	}
	h.cfg.Words["люстра"] = "extra2"
	if houseMap(h.cfg) {
		t.Fatal("misbinding")
	}
}

func TestHouseFailures(t *testing.T) {
	for _, tc := range []struct {
		mode, reason string
		posts        int
	}{{"changed", "GROUP_CHANGED", 0}, {"mute", "BLOCKED", 0}, {"lost", "ACTION_NETWORK", 1}, {"partial", "UNREACHABLE", 1}, {"stale", "UNCONFIRMED", 1}, {"same", "OK", 1}} {
		t.Run(tc.mode, func(t *testing.T) {
			h, b := houseFixture(t)
			b.fault = tc.mode
			row := h.houseChange(t.Context(), []string{"extra3"}, tc.mode != "same")[0]
			if len(b.posts) != tc.posts || row.Result != tc.reason || row.complete() != (tc.mode == "same") {
				t.Fatal(row, b.posts)
			}
			if tc.mode == "partial" && (row.Done != 1 || row.Before != "00" || row.After != "10") {
				t.Fatal(row)
			}
		})
	}
}

func makeSharedPacket(name string, rate uint64, data []byte) []byte {
	str := func(b []byte, n protowire.Number, x []byte) []byte {
		return protowire.AppendBytes(protowire.AppendTag(b, n, protowire.BytesType), x)
	}
	num := func(b []byte, n protowire.Number, x uint64) []byte {
		return protowire.AppendVarint(protowire.AppendTag(b, n, protowire.VarintType), x)
	}
	channel := num(num(str(str(nil, 2, []byte(name)), 3, data), 7, rate), 8, 1)
	body := num(str(nil, 252, str(nil, 1, channel)), 253, 158)
	return append(binary.LittleEndian.AppendUint32(nil, uint32(len(body))), body...)
}
func TestSharedFrames(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 3*time.Second)
	defer cancel()
	a, b := net.Pipe()
	defer b.Close()
	done := make(chan error, 1)
	go func() {
		req := make([]byte, len(vqeRequest()))
		if _, err := io.ReadFull(b, req); err != nil || !bytes.Equal(req, vqeRequest()) {
			done <- errCapture
			return
		}
		for _, p := range [][]byte{makeSharedPacket("raw_0", 16000, []byte{32, 1}), makeSharedPacket("vqe_0", 16000, bytes.Repeat([]byte{1, 0}, 200)), makeSharedPacket("vqe_0", 16000, bytes.Repeat([]byte{2, 0}, 760))} {
			for _, part := range [][]byte{p[:2], p[2:]} {
				if _, err := b.Write(part); err != nil {
					done <- err
					return
				}
			}
		}
		done <- nil
	}()
	active := true
	s, err := subscribeShared(ctx, a, func() bool { return active }, func(string) {})
	if err != nil {
		t.Fatal(err)
	}
	defer s.Release()
	f, err := s.ReadFrame(ctx)
	if err != nil || f[0] != 32 || f[199] != 32 || f[200] != 64 || f[len(f)-1] != 64 {
		t.Fatal(err, f[0], f[200])
	}
	if err = <-done; err != nil {
		t.Fatal(err)
	}
	active = false
	if _, err := s.ReadFrame(ctx); err != errMuted {
		t.Fatal(err)
	}
	for _, p := range [][]byte{[]byte{255}, makeSharedPacket("vqe_0", 44100, []byte{1, 2})[4:], makeSharedPacket("vqe_0", 16000, []byte{1})[4:]} {
		if packet(p, func([]byte) string { t.Fatal("bad frame used"); return "" }) != "FORMAT" {
			t.Fatal("invalid packet")
		}
	}
}

func TestHouseIdleAndNoSharedInput(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		api, b := houseFixture(t)
		s := &houseState{Rows: map[string]houseRow{}}
		wakes := 0
		released := true
		start := time.Now()
		e := &engine{allowed: api.allowed, notice: s.notify,
			wake: func(context.Context) error {
				wakes++
				if wakes == 1 {
					return nil
				}
				if time.Since(start) != 30*time.Second || !released {
					t.Fatal("did not return to wake after silence")
				}
				s.notify("NO_CHANNEL")
				return errCapture
			},
			question: func(context.Context, cueMode) (capture, error) {
				released = false
				return &simulatedMic{released: &released, idle: true}, nil
			},
			connect: func(context.Context) (link, error) { t.Fatal("silence sent to cloud"); return nil, errCloud }}
		l := houseLoop{s, e, api, func(context.Context, bool, bool) bool { return false }}
		if end := l.run(t.Context()); end != "NO_INPUT" || wakes != 2 || len(b.posts) != 0 || s.State != "NO_CHANNEL" {
			t.Fatal(end, s.State, wakes, len(b.posts))
		}
	})
}

func TestHouseNoAuthorityFromReply(t *testing.T) {
	for _, ev := range []event{{Type: "tts", Text: "Включи весь свет"}, {audio: []byte{1}}, {Type: "mcp", RPC: &rpcRequest{}}, {Type: "stt", Text: " "}} {
		w := &mockWire{events: make(chan event, 2)}
		w.events <- ev
		w.events <- event{Type: "stt", Text: "Включи весь свет"}
		if text, reason := houseTranscript(t.Context(), w); reason != "NO_STT" || text != "" {
			t.Fatal("unexpected command")
		}
	}
}
