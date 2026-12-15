package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing/synctest"
	"time"

	"github.com/coder/websocket"
	"testing"
)

// A missed utterance is not a broken socket. Retain the same connection
// when the server cleanly ends an empty turn.
func TestSilentFirstQuestionDoesNotPretendDisconnect(t *testing.T) {
	w := &mockWire{events: make(chan event, 4)}
	w.events <- event{Type: "stt"}
	w.events <- event{Type: "tts", State: "start"}
	w.events <- event{Type: "tts", State: "stop"}
	e := engine{allowed: func() bool { return true }, session: w, notice: func(string) {},
		speaker: func(context.Context) (player, error) { t.Fatal("empty turn played"); return nil, nil }}
	if _, err := e.reply(t.Context()); err != errNoSpeech || e.session != w {
		t.Fatalf("no speech mislabeled %v", err)
	}
}

// Observe the protocol at the far end of a real, local WebSocket. The same
// handler must read all three turns: blank, new question, explicit finish.
// No artificial replay or fake socket ID can satisfy the single-accept check.
func TestSilentThenNewQuestionOnSameWebSocket(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 20*time.Second)
	defer cancel()
	var accepts atomic.Int32
	result := make(chan error, 1)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if accepts.Add(1) != 1 {
			http.Error(w, "unexpected reconnect", http.StatusConflict)
			return
		}
		result <- func() error {
			c, err := websocket.Accept(w, r, nil)
			if err != nil {
				return err
			}
			defer c.CloseNow()
			readControl := func(kind, state string) error {
				k, b, err := c.Read(ctx)
				if err != nil {
					return err
				}
				var ev event
				if k != websocket.MessageText || json.Unmarshal(b, &ev) != nil || ev.Type != kind || ev.State != state || kind == "listen" && ev.Session != "one" {
					return fmt.Errorf("expected %s %s", kind, state)
				}
				return nil
			}
			send := func(s string) error { return c.Write(ctx, websocket.MessageText, []byte(s)) }
			if err := readControl("hello", ""); err != nil {
				return err
			}
			if err := send(`{"type":"hello","session_id":"one"}`); err != nil {
				return err
			}
			var first []byte
			for turn := 0; turn < 3; turn++ {
				if err := readControl("listen", "start"); err != nil {
					return err
				}
				var packet []byte
				// Each synthetic question has two voiced frames and the real pause.
				for j := 0; j < 2+int(pause/packetDuration); j++ {
					k, b, err := c.Read(ctx)
					if err != nil || k != websocket.MessageBinary || len(b) == 0 {
						return fmt.Errorf("turn %d missing binary packet %d", turn, j)
					}
					if j == 0 {
						packet = bytes.Clone(b)
					}
				}
				if err := readControl("listen", "stop"); err != nil {
					return err
				}
				switch turn {
				case 0:
					first = packet
					for _, s := range []string{`{"type":"stt","text":"  "}`, `{"type":"tts","state":"start"}`, `{"type":"tts","state":"stop"}`} {
						if err := send(s); err != nil {
							return err
						}
					}
				case 1:
					if bytes.Equal(first, packet) {
						return fmt.Errorf("first question was replayed")
					}
					if err := send(`{"type":"stt","text":"Сирень"}`); err != nil {
						return err
					}
					if err := send(`{"type":"tts","state":"start"}`); err != nil {
						return err
					}
					if err := c.Write(ctx, websocket.MessageBinary, packet); err != nil {
						return err
					}
					if err := send(`{"type":"tts","state":"stop"}`); err != nil {
						return err
					}
				case 2:
					if err := send(`{"type":"stt","text":"Джейкоб, закончили"}`); err != nil {
						return err
					}
				}
			}
			return nil
		}()
	}))
	defer server.Close()
	wakes, opened, dials, drains, commands := 0, 0, 0, 0, 0
	released := true
	var events []string
	e := engine{
		recoverLink: true, checkFirst: true, allowed: func() bool { return true },
		notice: func(s string) { events = append(events, s) },
		wake:   func(context.Context) error { wakes++; return nil },
		question: func(c context.Context, first bool) (capture, error) {
			if first != (opened == 0) || !released || opened >= 3 {
				t.Fatal("unexpected capture", events)
			}
			released = false
			gain := []int16{2000, 22, 400}[opened]
			opened++
			return &taggedMic{&simulatedMic{frames: 2, released: &released}, gain}, nil
		},
		connect: func(c context.Context) (link, error) {
			dials++
			return dial(c, credentials{URL: "ws" + strings.TrimPrefix(server.URL, "http"), MAC: "device", UUID: "client", Token: "fake"})
		},
		local: func(c context.Context, q string) string { commands++; return "" },
		speaker: func(c context.Context) (player, error) {
			if !released || opened != 2 {
				t.Fatal("player before ACK or on empty turn")
			}
			return &checkPlayer{t: t, ownsMic: new(bool), drained: &drains}, nil
		},
	}
	turns, err := e.conversation(ctx)
	if err != nil {
		t.Fatal(err, events)
	}
	if err = <-result; err != nil {
		t.Fatal(err)
	}
	trace := strings.Join(events, " ")
	if turns != 1 || drains != 1 || dials != 1 || accepts.Load() != 1 || wakes != 1 || commands != 1 || opened != 3 || !released ||
		strings.Count(trace, "EMPTY_STT") != 1 || strings.Count(trace, "LINK_REUSED") != 2 ||
		strings.Contains(trace, "WAIT_NEW_QUESTION") || strings.Contains(trace, "SOCKET_CLOSED") ||
		strings.Count(trace, "SPEAKING") != 1 || !strings.Contains(trace, "PROBE_MATCH") ||
		!strings.HasSuffix(trace, "FINISH_COMMAND") {
		t.Fatal(trace)
	}
	t.Logf("accepts=%d wakes=%d fresh_questions=2 completed=%d drains=%d finish=voice", accepts.Load(), wakes, turns, drains)
}

func TestBlankVariantsAndRealClosure(t *testing.T) {
	for _, tc := range []struct {
		name     string
		incoming []event
		closed   bool
		want     error
	}{
		{"bare blank", []event{{Type: "stt", Text: "   "}}, false, errNoSpeech},
		{"no transcript", []event{{Type: "tts", State: "stop"}}, false, errNoTranscript},
		{"no answer", []event{{Type: "stt", Text: "fixture"}, {Type: "tts", State: "stop"}}, false, errNoAnswer},
		{"blank then close", []event{{Type: "stt"}}, true, errCloud},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				w := &mockWire{events: make(chan event, 4)}
				for _, ev := range tc.incoming {
					w.events <- ev
				}
				if tc.closed {
					close(w.events)
				}
				e := engine{allowed: func() bool { return true }, session: w, recoverLink: true, notice: func(string) {},
					connect: func(context.Context) (link, error) { t.Fatal("unexpected second dial"); return nil, nil }}
				_, err := e.reply(t.Context())
				if err != tc.want {
					t.Fatal(err, tc.want)
				}
				if e.retryNext(t.Context(), err) != tc.closed {
					t.Fatal("wrong recovery")
				}
				if tc.closed {
					if e.session != nil {
						t.Fatal("closed connection retained")
					}
				} else {
					if tc.name == "bare blank" {
						w.events <- event{Type: "tts", State: "start"}
						w.events <- event{Type: "tts", State: "stop"}
					}
					if err := e.connectTurn(t.Context()); err != nil || e.session != w {
						t.Fatal("did not reuse")
					}
				}
			})
		})
	}
}

func TestFirstWriteFailureDoesNotClaimQuestion(t *testing.T) {
	released := false
	w := &taggedLink{mockWire: &mockWire{events: make(chan event)}, failedAt: 1}
	var events []string
	e := engine{allowed: func() bool { return true }, recoverLink: true, session: w,
		notice: func(s string) { events = append(events, s) },
		question: func(context.Context, bool) (capture, error) {
			return &simulatedMic{frames: 2, released: &released}, nil
		}}
	err := e.input(t.Context(), time.Time{})
	if !e.retryNext(t.Context(), err) || !released || w.sent != 1 {
		t.Fatal(err)
	}
	for _, s := range events {
		if s == "QUESTION" {
			t.Fatal("false send report")
		}
	}
	if !strings.Contains(strings.Join(events, " "), "SEND_FAILED") {
		t.Fatal(events)
	}
}
