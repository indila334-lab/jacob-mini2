package main

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"strings"
	"testing"
	"testing/synctest"
)

// Script only the cloud events. Let the real controller choose a connection,
// segment the question, send it and decide if a local write is allowed.
type interruptedReply struct {
	*taggedLink
	first        []event
	endAfterStop bool
}

func (w *interruptedReply) Stop(context.Context) error {
	w.stops++
	for _, ev := range w.first {
		w.events <- ev
	}
	if w.endAfterStop {
		close(w.events)
	}
	return nil
}

// No real device address, network or credentials. Count reads as well as writes
// to detect a replay even if the second command would only return ALREADY.
type oneLamp struct{ reads, writes int }

func (l *oneLamp) RoundTrip(req *http.Request) (*http.Response, error) {
	var body string
	switch req.Method + " " + req.URL.Path {
	case "GET /devices/test":
		l.reads++
		body = fmt.Sprintf(`{"status":"ok","id":"test","type":"devices.types.light","state":"online","capabilities":[{"type":%q,"retrievable":true,"state":{"instance":"on","value":%t}}]}`, onOff, l.writes != 0)
	case "POST /devices/actions":
		l.writes++
		body = fmt.Sprintf(`{"status":"ok","devices":[{"id":"test","capabilities":[{"type":%q,"state":{"instance":"on","action_result":{"status":"DONE"}}}]}]}`, onOff)
	default:
		return nil, fmt.Errorf("unexpected request")
	}
	return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(body)), Header: make(http.Header)}, nil
}

func TestVoiceRecoveryAfterTimeoutOrEmptyReply(t *testing.T) {
	packet := makePacket(t)
	light := event{Type: "stt", Text: "Включи лампу."}
	for _, tc := range []struct {
		name   string
		reply  []event
		close  bool
		want   string
		writes int
	}{
		{"server silent", nil, false, "REPLY_TIMEOUT", 0},
		{"action then silent", []event{light, light}, false, "REPLY_TIMEOUT", 1},
		{"action then empty answer then close", []event{light, {Type: "tts", State: "stop"}}, true, "LOCAL_COMPLETED", 1},
		{"transcript then empty answer then close", []event{{Type: "stt", Text: "тест"}, {Type: "tts", State: "start"}, {Type: "tts", State: "stop"}}, true, "EMPTY_REPLY", 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				lamp := &oneLamp{}
				home := homeClient(&homeConfig{Token: "fixture", Lights: map[string][]lightRef{"lamp": {{ID: "test", Type: "devices.types.light"}}}}, func() bool { return true })
				home.root = "https://test.invalid"
				home.http.Transport = lamp
				first := &interruptedReply{&taggedLink{mockWire: &mockWire{events: make(chan event, 6)}, peer: "old"}, tc.reply, tc.close}
				next := &taggedLink{mockWire: &mockWire{events: make(chan event, 6), audio: packet}, peer: "new"}
				wakes, opens, dials, plays := 0, 0, 0, 0
				released := true
				var events []string
				notice := func(s string) { events = append(events, s) }
				e := engine{
					recoverLink: true,
					allowed:     func() bool { return true },
					notice:      notice,
					wake:        func(context.Context) error { wakes++; return nil },
					local:       func(ctx context.Context, text string) string { return home.control(ctx, text, notice) },
					question: func(_ context.Context, cue cueMode) (capture, error) {
						initial := cue == firstCue
						if opens == 1 && cue != quietRetry && tc.want != "LOCAL_COMPLETED" {
							t.Fatal("unattended re-chime", cue)
						}
						if opens >= 2 && cue != nextCue {
							t.Fatal("successful answers must restore the note", cue)
						}
						if !released || initial != (opens == 0) || opens > 3 {
							t.Fatal("unexpected capture", events)
						}
						// Old audio is distinguishable from either new utterance.
						gain := []int16{2000, 11, 7, 0}[opens]
						opens++
						released = false
						return &taggedMic{&simulatedMic{frames: 2, released: &released, idle: opens == 4}, gain}, nil
					},
					connect: func(context.Context) (link, error) {
						dials++
						if dials == 1 && opens == 1 {
							return first, nil
						}
						if dials == 2 && opens == 2 {
							return next, nil
						}
						t.Fatal("connection without fresh speech", events)
						return nil, nil
					},
					speaker: func(context.Context) (player, error) {
						if !released || opens < 2 {
							t.Fatal("audio ownership", events)
						}
						plays++
						return &sink{}, nil
					},
				}
				n, err := e.conversation(t.Context())
				trace := strings.Join(events, " ")
				if err != nil || n != 2 || plays != 2 || wakes != 1 || opens != 4 || dials != 2 || !released ||
					first.sent != 2+int(pause/packetDuration) || next.sent != 2*first.sent ||
					first.stops != 1 || next.stops != 2 || first.maxPCM != 2000 || next.maxPCM != 11 ||
					lamp.writes != tc.writes || lamp.reads != 2*tc.writes ||
					strings.Count(trace, tc.want) != 1 || strings.Count(trace, "SESSION_CHANGED") != 1 ||
					strings.Count(trace, "LAMP_ON_VERIFIED") != tc.writes ||
					strings.Count(trace, "LINK_REUSED") != 1 || strings.Count(trace, "PLAYBACK_DRAINED") != 2 ||
					strings.Contains(trace, "SOCKET_CLOSED") != tc.close ||
					strings.Contains(trace, "CONTEXT_LIMIT") || !strings.HasSuffix(trace, "IDLE") {
					t.Fatalf("err=%v turns=%d reads=%d writes=%d %s", err, n, lamp.reads, lamp.writes, trace)
				}
				t.Logf("wakes=%d sockets=%d completed=%d fixture_lamp_writes=%d", wakes, dials, n, lamp.writes)
			})
		})
	}
}
