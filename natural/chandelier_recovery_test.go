package main

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
)

// Bench only. Reuse the single-request path twice at most. The first call
// owns and closes its wire. The second may only capture a new utterance.
func benchFreshRequest(ctx context.Context, e engine) (int, error) {
	notify := e.notice
	var ended, released, eligible, decided bool
	e.notice = func(s string) {
		switch s {
		case "END_PAUSE", "END_BUTTON":
			ended = true
		case "SOURCE_RELEASE_ACK":
			released = true
		case "REPLY_TIMEOUT", "SOCKET_CLOSED", "SERVER_ERROR":
			eligible = true
		case "RECOGNIZED", "REQUEST_ON", "REQUEST_OFF", "REQUEST_CANCEL":
			decided = true
		}
		notify(s)
	}
	n, err := e.conversation(ctx)
	if !e.chandelier || n != 0 || err != errCloud || !eligible || !ended || !released || decided || e.session != nil || ctx.Err() != nil || !e.allowed() {
		return n, err
	}
	e.wake = nil
	e.notice = notify
	question := e.question
	e.question = func(ctx context.Context, _ cueMode) (capture, error) {
		return question(ctx, nextCue)
	}
	return e.conversation(ctx)
}

type benchRequestWire struct {
	*interruptedReply
	closed bool
}

func (w *benchRequestWire) Close() { w.closed = true }

func TestBenchFreshChandelier(t *testing.T) {
	text := func(s string) []event { return []event{{Type: "stt", Text: s}} }
	on, off := text("Включи люстру"), text("Выключи люстру")
	for _, tc := range []struct {
		label  string
		first  []event
		end    string
		second []event
		want   string
	}{
		{"closed", nil, "SOCKET_CLOSED", on, "REQUEST_ON"},
		{"server", nil, "SERVER_ERROR", off, "REQUEST_OFF"},
		{"timeout and late old answer", nil, "", off, "REQUEST_OFF"},
		{"second failure", nil, "SOCKET_CLOSED", []event{}, ""},
		{"second ambiguous", nil, "SERVER_ERROR", text("Люстру"), "REQUEST_CANCEL"},
		{"first accepted", append(on, off...), "", nil, "REQUEST_ON"},
		{"first ambiguous", text("Люстру"), "", nil, "REQUEST_CANCEL"},
		{"first negative", text("Не включи люстру"), "", nil, "REQUEST_CANCEL"},
		{"empty", text(" "), "", nil, ""},
		{"early audio", []event{{audio: []byte{1}}}, "", nil, ""},
		{"cancel", nil, "SOCKET_CLOSED", nil, ""},
		{"mute", nil, "SOCKET_CLOSED", nil, ""},
	} {
		t.Run(tc.label, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				ctx, cancel := context.WithCancel(t.Context())
				defer cancel()
				wire := func(peer string, events []event, end string) *benchRequestWire {
					link := &taggedLink{mockWire: &mockWire{events: make(chan event, 4)}, peer: peer, ending: end}
					return &benchRequestWire{interruptedReply: &interruptedReply{link, events, end != ""}}
				}
				old := wire("old", tc.first, tc.end)
				fresh := wire("new", tc.second, "")
				allowed, released := true, true
				wakes, opens, dials := 0, 0, 0
				var decisions []string
				e := engine{chandelier: true, allowed: func() bool { return allowed },
					wake: func(context.Context) error { wakes++; return nil },
					notice: func(s string) {
						if strings.HasPrefix(s, "REQUEST_") {
							decisions = append(decisions, s)
						}
						if s == "SOCKET_CLOSED" {
							if tc.label == "cancel" {
								cancel()
							}
							if tc.label == "mute" {
								allowed = false
							}
						}
					},
					question: func(_ context.Context, cue cueMode) (capture, error) {
						if !released || opens > 1 || (opens == 0 && cue != firstCue) || (opens == 1 && (!old.closed || cue != nextCue)) {
							t.Fatal("unexpected capture", opens, cue)
						}
						if opens == 1 && tc.end == "" {
							old.events <- on[0]
						}
						gain := []int16{2000, 11}[opens]
						opens++
						released = false
						return &taggedMic{&simulatedMic{frames: 2, released: &released}, gain}, nil
					},
					connect: func(context.Context) (link, error) {
						dials++
						if dials == 1 {
							return old, nil
						}
						if dials != 2 || !old.closed {
							t.Fatal("unexpected reconnection")
						}
						return fresh, nil
					}}
				n, err := benchFreshRequest(ctx, e)
				attempts := 1
				if tc.second != nil {
					attempts = 2
				}
				frames := 2 + int(pause/packetDuration)
				if wakes != 1 || opens != attempts || dials != attempts || !released || !old.closed || old.stops != 1 || old.sent != frames || old.maxPCM != 2000 {
					t.Fatal("capture lifecycle", wakes, opens, dials, old.sent, old.maxPCM)
				}
				if attempts == 2 && (!fresh.closed || fresh.stops != 1 || fresh.sent != frames || fresh.maxPCM != 11) {
					t.Fatal("replayed or lost audio")
				}
				if attempts == 2 && tc.end == "" && len(old.events) != 1 {
					t.Fatal("late transcript consumed")
				}
				if n != len(decisions) || n > 1 || strings.Join(decisions, ",") != tc.want || (err == nil) != (tc.want != "") {
					t.Fatal(n, err, decisions)
				}
			})
		})
	}
}
