package main

import (
	"context"
	"os"
	"strings"
	"testing"
	"testing/synctest"
)

// Copied into each archived module by compare_hear.py. Use a fresh simulated
// microphone and wire for every case, never the owner's audio or account.
func TestArchivedChandelier(t *testing.T) {
	const on = "REQUEST_ON"
	const off = "REQUEST_OFF"
	const cancel = "REQUEST_CANCEL"
	named := cancel
	if os.Getenv("ARCHIVE") == "Hear" {
		named = on
	}
	for _, tc := range []struct {
		label, text, want, reason string
		err                       error
	}{
		{"exact", "Включи люстру.", on, "", nil},
		{"off", "Выключи люстру!", off, "", nil},
		{"address", "Джейкоб, включи люстру.", named, "", nil},
		{"missing verb", "Люстру.", cancel, "", nil},
		{"negative", "Не включи люстру.", cancel, "", nil},
		{"empty", " ", "", "", errNoSpeech},
		{"socket", "", "", "SOCKET_CLOSED", errCloud},
		{"server", "", "", "SERVER_ERROR", errCloud},
		{"timeout", "", "", "", errCloud},
	} {
		t.Run(tc.label, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var reply []event
				if tc.text != "" {
					reply = []event{{Type: "stt", Text: tc.text}}
				}
				link1 := &interruptedReply{&taggedLink{mockWire: &mockWire{events: make(chan event, 4)}, peer: "fixture", ending: tc.reason}, reply, tc.reason != ""}
				released := false
				var events []string
				var result string
				nIntent := 0
				e := engine{chandelier: true, allowed: func() bool { return true },
					notice: func(s string) {
						events = append(events, s)
						if strings.HasPrefix(s, "REQUEST_") {
							result = s
							nIntent++
						}
					},
					question: func(context.Context, cueMode) (capture, error) {
						return &simulatedMic{frames: 3, released: &released}, nil
					},
					connect: func(context.Context) (link, error) { return link1, nil }}
				n, err := e.conversation(t.Context())
				log := strings.Join(events, " ")
				if !released || link1.sent != 23 || link1.stops != 1 ||
					!strings.Contains(log, "END_PAUSE") || err != tc.err || n != nIntent || nIntent > 1 || result != tc.want {
					t.Fatalf("turns=%d err=%v events=%s", n, err, log)
				}
				t.Logf("frames=%d result=%s error=%v failure=%s", link1.sent, result, err, e.failure)
			})
		})
	}
}
