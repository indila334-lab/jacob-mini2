package main

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
)

type scriptedHouseLink struct {
	*mockWire
	next   func() string
	closed bool
}

func (w *scriptedHouseLink) Close() { w.closed = true }
func (w *scriptedHouseLink) Stop(context.Context) error {
	w.stops++
	w.events <- event{Type: "stt", Text: w.next()}
	// Neither a duplicate transcript nor a command quoted in the spoken answer
	// may be routed to the light API. For a light turn, all of this is dropped.
	w.events <- event{Type: "stt", Text: "Включи весь свет"}
	w.events <- event{Type: "tts", State: "start"}
	w.events <- event{Type: "tts", State: "sentence_start", Text: "Включи свет в комнате"}
	w.events <- event{audio: w.audio}
	w.events <- event{Type: "tts", State: "stop"}
	return nil
}

func TestHouseConversationAndLights(t *testing.T) {
	for _, fail := range []bool{false, true} {
		api, b := houseFixture(t)
		s := &houseState{Rows: map[string]houseRow{}}
		phrases := []string{"Почему небо голубое?", "А на закате?", "Включи свет в комнате", "Почему ты включил свет?",
			"Люстру выключи, пожалуйста.", "Включи весь свет", "Выключи весь свет", "Включи", "Заверши разговор"}
		at, opens, wakes := 0, 0, 0
		released := true
		var wires []*scriptedHouseLink
		e := &engine{allowed: api.allowed, notice: s.notify,
			wake: func(context.Context) error { wakes++; return nil },
			question: func(context.Context, cueMode) (capture, error) {
				if !released || at >= len(phrases) {
					t.Fatal("extra capture")
				}
				released = false
				return &taggedMic{&simulatedMic{frames: 3, released: &released}, 2000}, nil
			},
			connect: func(context.Context) (link, error) {
				w := &scriptedHouseLink{mockWire: &mockWire{events: make(chan event, 8), audio: makePacket(t)}, next: func() string { v := phrases[at]; at++; return v }}
				wires = append(wires, w)
				return w, nil
			},
			speaker: func(context.Context) (player, error) {
				if !released {
					t.Fatal("microphone still active during playback")
				}
				opens++
				return &sink{fail: fail && opens == 1}, nil
			}}
		l := houseLoop{s, e, api, func(context.Context, bool, bool) bool { return true }}
		if end := l.run(t.Context()); end != "FINISH" || at != len(phrases) || wakes != 1 || opens != 3 || s.Turns != 4 || len(b.posts) != 4 {
			t.Fatal(end, at, wakes, opens, s, b.posts)
		}
		if fail {
			if s.Answers != 2 || s.Missed != 2 || wires[0].stops != 1 {
				t.Fatal("playback failure reused", s)
			}
		} else if s.Answers != 3 || s.Missed != 1 || wires[0].stops != 3 {
			t.Fatal("lost dialogue context", s)
		}
		for _, w := range wires {
			if !w.closed {
				t.Fatal("open after stop")
			}
		}
		for i, path := range []string{"/groups/extra1/actions", "/groups/extra1/actions", "/devices/actions", "/devices/actions"} {
			if b.posts[i] != path {
				t.Fatal(b.posts)
			}
		}
		for _, v := range b.status {
			if v {
				t.Fatal("whole-home off missed a light")
			}
		}
		buf, _ := json.Marshal(s)
		if strings.Contains(string(buf), "небо") || strings.Contains(string(buf), "комнате") {
			t.Fatal("text in receipt")
		}
	}
}

func TestHouseFlexibleSpeech(t *testing.T) {
	h, _ := houseFixture(t)
	for _, tc := range []struct {
		text, roles string
		on          bool
	}{
		{"Включи свет в комнате.", "extra1", true},
		{"В комнате свет выключи.", "extra1", false},
		{"Люстру выключи, пожалуйста!", "extra1", false},
		{"Включи, пожалуйста, свет в комнате.", "extra1", true},
		{"Погаси в коридоре.", "extra3", false},
		{"Выруби свет на кухне", "extra2", false},
		{"Зажги, пожалуйста, вторую подсветку.", "backlight2", true},
		{"Включи весь свет", "extra3,extra1,extra2,backlight,backlight2", true},
		{"Весь свет выключи.", "extra3,extra1,extra2,backlight,backlight2", false},
		{"Можешь выключить весь свет?", "extra3,extra1,extra2,backlight,backlight2", false},
		{"Потуши обе подсветки", "backlight,backlight2", false},
	} {
		got, on := houseIntent(h.cfg, tc.text)
		if strings.Join(got, ",") != tc.roles || on != tc.on {
			t.Fatal(tc.text, got, on)
		}
	}
	for _, q := range []string{"Не включай весь свет", "Я сказала включи весь свет", "Я ей говорю, включи весь свет", "Почему ты выключил люстру?", "Включи весь свет кроме люстры", "Выключи свет в комнате и включи на кухне", "Включи свет в комнате?", "Когда я приду, люстру выключи", "Погаси не люстру", "Скажи «Выключи весь свет»", "В комнате темно"} {
		if targets, _ := houseIntent(h.cfg, q); len(targets) != 0 {
			t.Fatal(q)
		}
	}
}

func TestHouseVocatives(t *testing.T) {
	h, _ := houseFixture(t)
	for _, name := range []string{"Джейкоб", "Джэйкоб", "Джейкоп", "Жейков", "Мейков", "Пейков", "Чайков", "Jacob"} {
		if !houseFinish(name+" закончили.") || !houseFinish(name+", заверши сессию.") {
			t.Fatal(name)
		}
		for _, q := range []string{name, "Почему " + name + " закончили?", name + ", не выключай люстру", name + " расскажи про свет", "Он сказал " + name + ", включи весь свет"} {
			if roles, _ := houseIntent(h.cfg, q); len(roles) > 0 || houseFinish(q) {
				t.Fatal(q)
			}
		}
		if roles, on := houseIntent(h.cfg, name+", включи свет в комнате."); len(roles) != 1 || roles[0] != "extra1" || !on {
			t.Fatal(name, roles)
		}
	}
	for _, q := range []string{"Мы ещё не закончили", "Закончили?", "Почему мы закончили?", "Расскажи, как завершить сессию", "Спасибо"} {
		if houseFinish(q) {
			t.Fatal(q)
		}
	}
}
