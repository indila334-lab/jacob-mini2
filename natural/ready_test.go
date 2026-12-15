package main

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

type tapDuringWait struct{ tapped, closed bool }

func (p *tapDuringWait) pressed() bool { p.tapped = true; return true }
func (p *tapDuringWait) close()        { p.closed = true }

type oldConnection struct {
	*taggedLink
	closed bool
}

func (s *oldConnection) Close() { s.closed = true }

func TestWaitTapIsFreshInputNotReplay(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		pad := &tapDuringWait{}
		stale := &oldConnection{taggedLink: &taggedLink{mockWire: &mockWire{events: make(chan event, 4), hang: true}, peer: "waiting"}}
		fresh := &taggedLink{mockWire: &mockWire{events: make(chan event, 4), command: true}, peer: "fresh"}
		released := true
		var opened, dials, wakes int
		var events []string
		e := engine{
			allowed: func() bool { return true },
			notice:  func(s string) { events = append(events, s) },
			waitButton: func() waitPad {
				if opened == 1 {
					return pad
				}
				return nil
			},
			wake: func(context.Context) error { wakes++; return nil },
			question: func(_ context.Context, cue cueMode) (capture, error) {
				if !released || opened > 1 || opened == 0 && cue != firstCue {
					t.Fatal("acquisition", events)
				}
				if opened == 1 {
					if !stale.closed || !pad.closed || cue != nextCue {
						t.Fatal("old resources still open or no deliberate invitation")
					}
					stale.events <- event{Type: "stt", Text: "Включи лампу."}
				}
				gain := []int16{400, 4}[opened]
				opened++
				released = false
				return &taggedMic{&simulatedMic{frames: 3, released: &released}, gain}, nil
			},
			local: func(context.Context, string) string { t.Fatal("old text delivered to actuator"); return "" },
			connect: func(context.Context) (link, error) {
				dials++
				if dials == 1 {
					return stale, nil
				}
				if dials == 2 && opened == 2 {
					return fresh, nil
				}
				t.Fatal("did not wait for new user input")
				return nil, nil
			},
		}
		begin := time.Now()
		n, err := e.conversation(t.Context())
		trace := strings.Join(events, " ")
		if n != 0 || err != nil || time.Since(begin) > 2*packetDuration || !pad.tapped || !released ||
			wakes != 1 || opened != 2 || dials != 2 || stale.maxPCM != 400 || fresh.maxPCM != 4 || stale.stops != 1 || fresh.stops != 1 ||
			strings.Count(trace, "WAIT_CANCELLED") != 1 || strings.Contains(trace, "TIMEOUT") || !strings.HasSuffix(trace, "FINISH_COMMAND") {
			t.Fatal(err, trace)
		}
	})
}

func TestWaitTapCannotStopRecognizedTurn(t *testing.T) {
	packet := makePacket(t)
	synctest.Test(t, func(t *testing.T) {
		w := &mockWire{events: make(chan event, 4)}
		w.events <- event{Type: "stt", Text: "тест"}
		pad := &tapDuringWait{}
		var events []string
		e := engine{allowed: func() bool { return true }, session: w,
			notice:     func(s string) { events = append(events, s) },
			waitButton: func() waitPad { return pad },
			speaker:    func(context.Context) (player, error) { return &sink{}, nil }}
		go func() {
			time.Sleep(time.Second)
			w.events <- event{Type: "tts", State: "start"}
			w.events <- event{audio: packet}
			w.events <- event{Type: "tts", State: "stop"}
		}()
		_, err := e.reply(t.Context())
		if err != nil || pad.tapped || !pad.closed || strings.Join(events, " ") != "RECOGNIZED SPEAKING PLAYBACK_DRAINED" {
			t.Fatal(err, events)
		}
	})
}

func TestNoChimeLoopAfterTwoUnansweredInputs(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var opened, dials, wakes int
		released := true
		var events []string
		e := engine{
			recoverLink: true,
			allowed:     func() bool { return true },
			notice:      func(s string) { events = append(events, s) },
			wake:        func(context.Context) error { wakes++; return nil },
			question: func(_ context.Context, cue cueMode) (capture, error) {
				if !released || opened >= 3 || cue != []cueMode{firstCue, quietRetry, quietRetry}[opened] {
					t.Fatal("unexpected repeated cue", cue)
				}
				opened++
				released = false
				return &simulatedMic{frames: 3, released: &released, idle: opened == 3}, nil
			},
			connect: func(context.Context) (link, error) {
				dials++
				return &mockWire{events: make(chan event, 2), hang: true}, nil
			},
		}
		n, err := e.conversation(t.Context())
		trace := strings.Join(events, " ")
		if err != nil || n != 0 || !released || dials != 2 || wakes != 1 || strings.Count(trace, "REPLY_TIMEOUT") != 2 ||
			strings.Count(trace, "INPUT_MS=0,1380,180") != 2 || !strings.HasSuffix(trace, "IDLE") {
			t.Fatal(err, trace)
		}
	})
}
