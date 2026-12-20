package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
)

// Test overlay only. The phone model supplies a throwaway trial directory.
// Drive real Go decision and receipt code with simulated audio and cloud links.
func TestPhoneFreshFixture(t *testing.T) {
	dir := os.Getenv("FIXTURE_DIR")
	cfg, err := loadCredentials(filepath.Join(dir, "client.json"))
	if err != nil || cfg.URL != "wss://example.invalid" || !cfg.FreshChandelier || !cfg.Chandelier || cfg.Home != nil {
		t.Fatal("fixture config")
	}
	p := &progress{dir: dir}
	p.notice("ARMED")
	wakes, opens, dials := 0, 0, 0
	released := true
	e := engine{notice: p.notice, allowed: func() bool { return true },
		wake: func(context.Context) error { wakes++; p.notice("NAME"); return nil },
		question: func(_ context.Context, cue cueMode) (capture, error) {
			if !released || opens > 1 || (opens == 0 && cue != firstCue) || (opens == 1 && cue != nextCue) {
				t.Fatal("capture")
			}
			opens++
			released = false
			p.notice("CUE_NOTES")
			p.notice("RING_ON")
			p.notice("READY")
			return &simulatedMic{frames: 3, released: &released}, nil
		},
		connect: func(context.Context) (link, error) {
			dials++
			w := &taggedLink{mockWire: &mockWire{events: make(chan event, 4)}, peer: "second"}
			if dials == 1 || os.Getenv("FIXTURE_CASE") == "offline" {
				w.peer = "first"
				w.ending = "SOCKET_CLOSED"
				return &interruptedReply{w, nil, true}, nil
			}
			text := "Включи люстру"
			if os.Getenv("FIXTURE_CASE") == "ambiguous" {
				text = "Люстру"
			}
			return &interruptedReply{w, []event{{Type: "stt", Text: text}}, false}, nil
		}}
	e.configureChandelier(cfg)
	n, err := e.conversation(t.Context())
	if !released || wakes != 1 || opens != 2 || dials != 2 {
		t.Fatal("input count")
	}
	if err != nil {
		if err == errCloud && n == 0 && os.Getenv("FIXTURE_CASE") == "offline" {
			p.notice("OFFLINE")
			os.Exit(6)
		}
		t.Fatal(err)
	}
	if n != 1 || p.save(os.Getenv("FIXTURE_RUN"), os.Getenv("FIXTURE_RELEASE"), n) != nil {
		t.Fatal("outcome")
	}
}
