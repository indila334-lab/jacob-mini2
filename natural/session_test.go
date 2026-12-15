package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"github.com/coder/websocket"
)

func TestExplicitContextOnly(t *testing.T) {
	for _, tc := range []struct{ kind, raw, want string }{
		{"error", `{"code":"context_length_exceeded"}`, "CONTEXT_LIMIT_EXPLICIT"},
		{"alert", `{"error":{"code":"CONTEXT_WINDOW_EXCEEDED"}}`, "CONTEXT_LIMIT_EXPLICIT"},
		{"goodbye", `{"reason":"context_limit_reached"}`, "CONTEXT_LIMIT_EXPLICIT"},
		{"goodbye", `{"text":"context_length_exceeded"}`, "SERVER_GOODBYE"},
		{"goodbye", `{}`, "SERVER_GOODBYE"},
		{"error", `{"code":"rate_limit"}`, "SERVER_ERROR"},
		{"stt", `{"code":"context_overflow"}`, ""},
		{"tts", `{"text":"context_limit_reached"}`, ""},
	} {
		if got := endSignal(tc.kind, []byte(tc.raw)); got != tc.want {
			t.Fatal(got, tc.want)
		}
	}
}

type taggedLink struct {
	*mockWire
	peer, ending       string
	failedAt           int
	acceptSeed, closed bool
	maxPCM             int16
}

func (l *taggedLink) finishSession() bool { l.closed = true; return l.acceptSeed }
func (l *taggedLink) peerHash() [32]byte  { return sha256.Sum256([]byte(l.peer)) }
func (l *taggedLink) endReason() string   { return l.ending }
func (l *taggedLink) Send(ctx context.Context, f *frame) error {
	for _, v := range f {
		l.maxPCM = max(l.maxPCM, v)
	}
	l.sent++
	if l.sent == l.failedAt {
		return errCloud
	}
	return nil
}
func (l *taggedLink) Stop(ctx context.Context) error {
	if l.ending != "" {
		l.stops++
		close(l.events)
		return nil
	}
	return l.mockWire.Stop(ctx)
}

type taggedMic struct {
	*simulatedMic
	gain int16
}

func (m *taggedMic) ReadFrame(c context.Context) (frame, error) {
	f, err := m.simulatedMic.ReadFrame(c)
	for i := range f {
		f[i] *= m.gain
	}
	return f, err
}

func TestFreshQuestionNoReplay(t *testing.T) {
	audio := makePacket(t)
	for _, tc := range []struct {
		ending    string
		failedAt  int
		wakeAgain bool
	}{
		{"SERVER_GOODBYE", 0, false}, {"CONTEXT_LIMIT_EXPLICIT", 0, true}, {"SOCKET_CLOSED", 2, false},
	} {
		t.Run(tc.ending, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				wakes, questions, connections, plays := 0, 0, 0, 0
				released := false
				streams := []*taggedLink{}
				var markers []string
				e := engine{
					recoverLink: true,
					notice:      func(s string) { markers = append(markers, s) },
					allowed:     func() bool { return true },
					wake:        func(context.Context) error { wakes++; return nil },
					question: func(_ context.Context, cue cueMode) (capture, error) {
						first := cue == firstCue
						questions++
						if first != (questions == 1) {
							t.Fatal("spurious wake")
						}
						released = false
						src := &simulatedMic{frames: 5, released: &released, idle: questions > 2}
						if first {
							return &taggedMic{src, 1700}, nil
						}
						return &taggedMic{src, 13}, nil
					},
					connect: func(context.Context) (link, error) {
						connections++
						stream := &taggedLink{mockWire: &mockWire{events: make(chan event, 7), audio: audio}, peer: fmt.Sprint(connections)}
						if connections == 1 {
							stream.ending = tc.ending
							stream.failedAt = tc.failedAt
						}
						streams = append(streams, stream)
						return stream, nil
					},
					speaker: func(context.Context) (player, error) {
						if !released {
							t.Fatal("play before release")
						}
						plays++
						return &sink{}, nil
					},
				}
				turns, err := e.conversation(t.Context())
				if err != nil || turns != 1 || connections != 2 || plays != 1 || wakes != 1 || questions != 3 {
					t.Fatal(turns, err, markers)
				}
				if streams[0].maxPCM != 1700 || streams[1].maxPCM != 13 || streams[1].stops != 1 {
					t.Fatal("replayed or mixed streams")
				}
				events := strings.Join(markers, " ")
				if !strings.Contains(events, "SESSION_CHANGED") || !strings.Contains(events, "WAIT_NEW_QUESTION") || strings.Contains(events, "NEW_SESSION_REPLIED") != tc.wakeAgain {
					t.Fatal(events)
				}
			})
		})
	}
}

func checkData(mode string) probeConfig {
	cfg := probeConfig{Mode: mode, Salt: strings.Repeat("a", 32)}
	cfg.Digest = fmt.Sprintf("%x", sha256.Sum256([]byte(cfg.Salt+" тестовый предмет")))
	if mode == "bridge" {
		cfg.Note = "тестовый предмет"
	}
	return cfg
}
func TestMemoryRequiresClosedDifferentSessionAndBlindQuestion(t *testing.T) {
	for _, tc := range []struct {
		peer, ask, answer, want string
		closed                  bool
	}{
		{"new", askPhrase, "Тестовый предмет.", "MEMORY_MATCH", true},
		{"new", askPhrase, "Это тестовый предмет.", "MEMORY_MENTION", true},
		{"new", askPhrase, "", "MEMORY_NO_TEXT", true},
		{"new", askPhrase, "Пусто", "MEMORY_NO_MATCH", true},
		{"new", askPhrase + " тестовый предмет", "тестовый предмет", "MEMORY_WRONG_QUESTION", true},
		{"old", askPhrase, "тестовый предмет", "MEMORY_SAME_SESSION", true},
		{"new", askPhrase, "тестовый предмет", "MEMORY_CLOSE_UNCONFIRMED", false},
	} {
		t.Run(tc.want, func(t *testing.T) {
			original := &taggedLink{mockWire: &mockWire{}, peer: "old", acceptSeed: tc.closed}
			var got string
			e := engine{session: original, probe: &memoryProbe{cfg: checkData("native")}, notice: func(s string) { got = s }}
			e.peerConnected()
			e.checkMemory(seedPhrase+" тестовый предмет", "")
			if !original.closed {
				t.Fatal("did not close")
			}
			if tc.closed {
				if e.session != nil || got != "MEMORY_FIRST_CLOSED" || e.probe.cfg.Note != "" {
					t.Fatal("retained first connection or answer")
				}
				e.session = &taggedLink{mockWire: &mockWire{}, peer: tc.peer}
				e.peerConnected()
				e.checkMemory(tc.ask, tc.answer)
			}
			if got != tc.want || !e.probe.done {
				t.Fatal(got)
			}
		})
	}
}

func TestNoImplicitMemory(t *testing.T) {
	m := &fakeMemory{}
	hooks := MemoryHooks{Backend: m, Restorer: m, Identity: Identity{Agent: "test"}}
	hooks.complete(t.Context(), Exchange{Question: "a", Answer: "b"})
	hooks.restore(t.Context(), "")
	if m.stored+m.recalls+m.restores != 0 {
		t.Fatal("silent transcript collection")
	}
	p := &memoryProbe{cfg: checkData("bridge")}
	if !p.cfg.valid() || p.requested("не "+readPhrase) || !p.requested(readPhrase) {
		t.Fatal("note consent")
	}
	p.shared = true
	if p.requested(readPhrase) {
		t.Fatal("repeat note")
	}
	cfg := p.cfg
	cfg.Mode = "native"
	if cfg.valid() {
		t.Fatal("native recall accepted seeded answer")
	}
}

func TestWireSessionFinishAndClassification(t *testing.T) {
	for _, mode := range []string{"normal", "overflow", "ordinary"} {
		t.Run(mode, func(t *testing.T) {
			result := make(chan string, 1)
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				c, err := websocket.Accept(w, r, nil)
				if err != nil {
					result <- "accept"
					return
				}
				defer c.CloseNow()
				ctx := r.Context()
				if _, _, err := c.Read(ctx); err != nil {
					result <- "hello"
					return
				}
				_ = c.Write(ctx, websocket.MessageText, []byte(`{"type":"hello","session_id":"private-fixture"}`))
				if mode == "normal" {
					_, _, err := c.Read(ctx)
					if websocket.CloseStatus(err) != websocket.StatusNormalClosure {
						result <- "bad-close"
						return
					}
				} else if mode == "overflow" {
					_ = c.Write(ctx, websocket.MessageText, []byte(`{"type":"error","error":{"code":"context_length_exceeded"},"text":"fixture-private"}`))
				} else {
					_ = c.Write(ctx, websocket.MessageText, []byte(`{"type":"goodbye","reason":"close"}`))
				}
				result <- "ok"
			}))
			defer server.Close()
			ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
			defer cancel()
			stream, err := dial(ctx, credentials{URL: "ws" + strings.TrimPrefix(server.URL, "http"), MAC: "fixture", UUID: "client", Token: "fake"})
			if err != nil {
				t.Fatal(err)
			}
			defer stream.Close()
			w := stream.(*wire)
			if mode == "normal" && !w.finishSession() {
				t.Fatal("handshake not confirmed")
			}
			select {
			case _, ok := <-w.Events():
				if ok {
					t.Fatal("control event escaped")
				}
			case <-ctx.Done():
				t.Fatal("not closed")
			}
			if got := <-result; got != "ok" {
				t.Fatal(got)
			}
			if mode == "overflow" && w.endReason() != "CONTEXT_LIMIT_EXPLICIT" || mode == "ordinary" && w.endReason() != "SERVER_GOODBYE" {
				t.Fatal(w.endReason())
			}
		})
	}
}

func TestReceiptRedaction(t *testing.T) {
	dir := t.TempDir()
	p := &progress{dir: dir}
	for _, event := range []string{"ARMED", "NAME", "CUE_NOTES", "PROBE_MATCH", "LAMP_ON_VERIFIED", "LAMP_OFF_ALREADY", "BACKLIGHT_ON_VERIFIED", "BACKLIGHT2_OFF_VERIFIED", "SERVER_GOODBYE", "CONTEXT_LIMIT_EXPLICIT", "SESSION_CHANGED", "NEW_SESSION_REPLIED", "MEMORY_MATCH", "CHECK_COMPLETE"} {
		p.notice(event)
	}
	if err := p.save("run", "release", 2); err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(filepath.Join(dir, "outcome.json"))
	var result outcome
	if json.Unmarshal(data, &result) != nil || result.ContextLimits != 1 || result.OtherEnds != 1 || result.NewSessions != 1 || result.AfterLimit != 1 || result.LightChanges != "101001" || result.Check != "MEMORY_MATCH" {
		t.Fatal(string(data))
	}
}
