package main

import (
	"context"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

type earlyLightLink struct {
	lightWire
	closeCount int
	script     [][]event
}

func (w *earlyLightLink) Close() { w.closeCount++ }
func (w *earlyLightLink) Stop(context.Context) error {
	for _, ev := range w.script[w.stops] {
		w.events <- ev
	}
	w.stops++
	return nil
}

func TestQuickLightFollowup(t *testing.T) {
	for _, mode := range []string{"drained", "still speaking", "idle", "mute", "capture failed"} {
		t.Run(mode, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				lamp := &oneLamp{}
				h := homeClient(&homeConfig{Token: "fixture", Lights: map[string][]lightRef{"backlight2": {{"test", "devices.types.light"}}}}, func() bool { return true })
				h.root = "https://test.invalid"
				h.http.Transport = lamp
				request := &rpcRequest{Method: "tools/call"}
				request.Params.Name = receiptTool
				command := event{Type: "stt", Text: "Включи вторую подсветку."}
				initial := []event{command, command, {Type: "mcp", RPC: request}, {Type: "tts", State: "start"}, {audio: []byte{123}}}
				finish := []event{{Type: "stt", Text: "Джейкоб, закончили."}}
				makeWire := func(script ...[]event) *earlyLightLink {
					return &earlyLightLink{lightWire: lightWire{mockWire: &mockWire{events: make(chan event, 12)}}, script: script}
				}
				first := makeWire(initial, finish)
				next := makeWire(finish)
				start := time.Now()
				released, allowed := true, true
				opens, dials := 0, 0
				var notes []string
				e := engine{
					notice:  func(s string) { notes = append(notes, s) },
					allowed: func() bool { return allowed },
					speaker: func(context.Context) (player, error) { t.Fatal("old report was played"); return nil, nil },
					connect: func(context.Context) (link, error) {
						dials++
						if dials == 1 {
							return first, nil
						}
						if mode != "still speaking" || first.closeCount != 1 {
							t.Fatal("unnecessary or overlapping fresh link")
						}
						return next, nil
					},
					question: func(c context.Context, cue cueMode) (capture, error) {
						if !released {
							t.Fatal("microphone overlap")
						}
						opens++
						if opens == 2 {
							if cue != nextCue || lamp.writes != 1 || time.Since(start) > time.Second {
								t.Fatal("did not promptly invite after verified transition", notes)
							}
							// The next microphone is already opening. The cloud has not
							// finished the previous report. A stale STT must never take effect.
							if mode == "drained" {
								first.events <- event{Type: "tts", State: "stop"}
							}
							synctest.Wait()
							if mode == "capture failed" {
								return nil, errCapture
							}
							if mode == "mute" {
								allowed = false
							}
						}
						released = false
						return &simulatedMic{frames: 3, released: &released, idle: opens == 2 && mode == "idle"}, nil
					},
				}
				e.local = func(c context.Context, s string) string { return e.lightControl(c, h, s, true) }
				turns, err := e.conversation(t.Context())
				if mode == "mute" || mode == "capture failed" {
					if err == nil {
						t.Fatal("unexpected success")
					}
				} else if err != nil || turns != 1 {
					t.Fatal(turns, err)
				}
				if e.pendingLight != nil || lamp.reads != 2 || lamp.writes != 1 || !released || first.closeCount != 1 || opens != 2 || len(first.results) != 1 || first.results[0] != "Включил вторую подсветку." {
					t.Fatal(notes, first.results, opens, lamp)
				}
				log := strings.Join(notes, " ")
				if strings.Contains(log, "PLAYBACK_DRAINED") || strings.Count(log, "LIGHT_FAST") != 1 {
					t.Fatal(log)
				}
				if mode == "drained" && (dials != 1 || first.stops != 2 || !strings.Contains(log, "LINK_REUSED")) {
					t.Fatal(log)
				}
				if mode == "still speaking" && (dials != 2 || next.stops != 1 || !strings.Contains(log, "LIGHT_NEW_LINK")) {
					t.Fatal(log)
				}
			})
		})
	}
}

func TestQuickLightNoEarlyCueWithoutVerifiedAction(t *testing.T) {
	lamp := &oneLamp{}
	h := homeClient(&homeConfig{Token: "fixture", Lights: map[string][]lightRef{"lamp": {{"test", "devices.types.light"}}}}, func() bool { return true })
	h.root = "https://test.invalid"
	h.http.Transport = lamp
	e := engine{notice: func(string) {}}
	for _, tc := range []struct {
		request string
		quick   bool
	}{{"Выключи лампу", true}, {"Включи лампу", false}, {"Включи лампу", true}, {"Выключи первую подсветку", true}, {"Я прошу выключить", true}} {
		e.lightControl(t.Context(), h, tc.request, tc.quick)
		if e.quickVerified {
			t.Fatal(tc)
		}
	}
	if lamp.writes != 1 {
		t.Fatal(lamp)
	}
}
