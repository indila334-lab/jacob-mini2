package main

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
)

func TestChandelierOneShot(t *testing.T) {
	for phrase, want := range map[string]string{"Включи люстру.": "REQUEST_ON", "выключи люстру!": "REQUEST_OFF", "Не включи люстру": "REQUEST_CANCEL", "Включи люстру?": "REQUEST_CANCEL", "Включи люстру и коридор": "REQUEST_CANCEL", "включи свет в коридоре": "REQUEST_CANCEL", "Выключу люстру": "REQUEST_CANCEL", "Джейкоб, закончили": "REQUEST_CANCEL"} {
		t.Run(phrase, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				w := &earlyLightLink{lightWire: lightWire{mockWire: &mockWire{events: make(chan event, 12)}}, script: [][]event{{{Type: "stt", Text: phrase}, {Type: "stt", Text: "Включи люстру."}, {Type: "tts", State: "start"}}}}
				released := false
				var notes []string
				e := engine{chandelier: true, allowed: func() bool { return true }, notice: func(s string) { notes = append(notes, s) },
					connect: func(context.Context) (link, error) { return w, nil },
					question: func(context.Context, cueMode) (capture, error) {
						return &simulatedMic{frames: 3, released: &released}, nil
					},
					speaker: func(context.Context) (player, error) { t.Fatal("cloud playback"); return nil, nil },
					local:   func(context.Context, string) string { t.Fatal("speaker action"); return "" }}
				n, err := e.conversation(t.Context())
				log := strings.Join(notes, " ")
				if n != 1 || err != nil || !released || w.closeCount != 1 || !strings.Contains(log, want) || strings.Count(log, "REQUEST_") != 1 {
					t.Fatal(n, err, log)
				}
			})
			p := progress{dir: t.TempDir()}
			p.notice("NAME")
			p.notice(want)
			if err := p.save("trial", "kit", 1); err != nil {
				t.Fatal(err)
			}
			b, err := os.ReadFile(filepath.Join(p.dir, "outcome.json"))
			if err != nil || !strings.Contains(string(b), want) || strings.Contains(string(b), phrase) {
				t.Fatal("outcome")
			}
		})
	}
}
