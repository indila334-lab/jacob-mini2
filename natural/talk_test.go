package main

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

// First chat ends with 30 seconds of silence. A new wake opens a new
// conversation. Ending that chat must also return to local wake, not exit.
func TestTalkRearms(t *testing.T) {
	audio := makePacket(t)
	synctest.Test(t, func(t *testing.T) {
		wakes, dials, questions, played := 0, 0, 0, 0
		var idleStart time.Time
		var events []string
		released := true
		e := engine{talk: true, allowed: func() bool { return true },
			notice: func(s string) { events = append(events, s) },
			wake: func(context.Context) error {
				if !released || dials != wakes {
					t.Fatal("old input or missing chat")
				}
				wakes++
				if wakes == 2 && time.Since(idleStart) != 30*time.Second {
					t.Fatal("wrong follow window")
				}
				if wakes > 3 {
					t.Fatal("ignored explicit stop")
				}
				return nil
			},
			question: func(_ context.Context, cue cueMode) (capture, error) {
				questions++
				first := questions == 1 || questions == 25 || questions == 26
				if !released || first != (cue == firstCue) {
					t.Fatal("unexpected capture", questions, cue)
				}
				released = false
				if questions == 24 {
					idleStart = time.Now()
				}
				return &simulatedMic{frames: 3, released: &released, idle: questions == 24}, nil
			},
			connect: func(context.Context) (link, error) {
				dials++
				w := &mockWire{events: make(chan event, 6), audio: audio, command: dials == 2}
				if dials == 3 {
					return &interruptedReply{&taggedLink{mockWire: w}, []event{{Type: "stt", Text: "Верни Алису."}}, false}, nil
				}
				return w, nil
			},
			speaker: func(context.Context) (player, error) {
				if !released {
					t.Fatal("playback before release")
				}
				played++
				return &sink{}, nil
			}}
		n, err := e.runDialogues(t.Context())
		log := strings.Join(events, " ")
		if n != 23 || err != nil || wakes != 3 || dials != 3 || played != 23 || !released || e.session != nil || strings.Count(log, "TALK_WAIT_NAME") != 2 || !strings.HasSuffix(log, "TALK_STOP FINISH_COMMAND") {
			t.Fatal(n, err, wakes, dials, played, log)
		}
	})
}
func TestTalkStop(t *testing.T) {
	for _, s := range []string{"Верни Алису?", "Как сказать верни Алису", "Не верни Алису", "Джейкоб, закончили", "Заверши разговор"} {
		if returnStockCommand(s) {
			t.Fatal(s)
		}
	}
	for _, err := range []error{errMuted, errCapture, errRelease, context.Canceled} {
		calls := 0
		e := engine{talk: true, notice: func(string) {}, allowed: func() bool { return true }, wake: func(context.Context) error { calls++; return err }}
		if _, got := e.runDialogues(t.Context()); got != err || calls != 1 {
			t.Fatal(got, calls)
		}
	}
}
