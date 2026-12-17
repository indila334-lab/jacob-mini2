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

func TestChandelierLabels(t *testing.T) {
	for s, want := range map[string]string{
		"Джейкоб, включи люстру.": "HEARD_ON", "Пейков, выключи люстру!": "HEARD_OFF",
		"Мейков включи люстру": "HEARD_ON", "Пожалуйста, погаси люстру": "HEARD_OFF",
		"Включи, пожалуйста, люстру.": "HEARD_ON", "Выключи люстру, пожалуйста!": "HEARD_OFF",
		"Не включи люстру": "HEARD_STOP", "Включи люстру?": "HEARD_QUESTION",
		"Включи люстру и выключи люстру": "HEARD_EXTRA", "Я сказала включи люстру": "HEARD_EXTRA",
		"Включи люстру потом": "HEARD_EXTRA", "Люстру": "HEARD_LAMP", "включи": "HEARD_VERB",
		"Личное сообщение": "HEARD_OTHER", "ключи люстру": "HEARD_LAMP",
		"Выключи люстру. Нет, включи": "HEARD_STOP", "Выключу люстру": "HEARD_LAMP",
	} {
		got, hint := chandelierIntent(s)
		expected := "REQUEST_CANCEL"
		if want == "HEARD_ON" {
			expected = "REQUEST_ON"
		}
		if want == "HEARD_OFF" {
			expected = "REQUEST_OFF"
		}
		if got != expected || hint != want {
			t.Errorf("%q %v %v", s, got, hint)
		}
		p := progress{dir: t.TempDir()}
		p.notice(hint)
		b, err := os.ReadFile(filepath.Join(p.dir, "voice"))
		if err != nil || string(b) != "VOICE 1 "+want+"\n" {
			t.Fatal("unapproved event", string(b), err)
		}
	}
}

func TestChandelierNoTextReportsCause(t *testing.T) {
	for _, tc := range []struct {
		want   string
		events []event
		close  bool
		reason string
	}{
		{"EMPTY_STT", []event{{Type: "stt", Text: " "}}, false, ""},
		{"MISSING_STT", []event{{Type: "tts", State: "stop"}}, false, ""},
		{"AUDIO_BEFORE_STT", []event{{audio: []byte{1}}, {Type: "stt", Text: "Включи люстру"}}, false, ""},
		{"REPLY_TIMEOUT", nil, false, ""},
		{"SOCKET_CLOSED", nil, true, ""},
		{"SERVER_ERROR", nil, true, "SERVER_ERROR"},
	} {
		t.Run(tc.want, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				w := &interruptedReply{&taggedLink{mockWire: &mockWire{events: make(chan event, 6)}, peer: "fixture", ending: tc.reason}, tc.events, tc.close}
				released := false
				var events []string
				calls := 0
				e := engine{chandelier: true, allowed: func() bool { return true },
					notice:  func(s string) { events = append(events, s) },
					connect: func(context.Context) (link, error) { calls++; return w, nil },
					question: func(context.Context, cueMode) (capture, error) {
						return &simulatedMic{frames: 3, released: &released}, nil
					}}
				n, err := e.conversation(t.Context())
				log := strings.Join(events, " ")
				if err == nil || n != 0 || !released || calls != 1 || w.stops != 1 || strings.Contains(log, "REQUEST_") || strings.Count(log, tc.want) != 1 {
					t.Fatal(n, err, log)
				}
			})
		})
	}
}
