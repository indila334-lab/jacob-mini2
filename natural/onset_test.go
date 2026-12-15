package main

import (
	"context"
	"os"
	"reflect"
	"testing"
	"time"
)

type firstWord struct {
	frames   []frame
	sent     int
	released bool
}

func (w *firstWord) ReadFrame(context.Context) (frame, error) {
	if w.sent >= len(w.frames) {
		return frame{}, nil
	}
	w.sent++
	return w.frames[w.sent-1], nil
}
func (w *firstWord) Release() error { w.released = true; return nil }

type probeWire struct {
	*mockWire
	seen []frame
}

func (w *probeWire) Send(_ context.Context, f *frame) error { w.seen = append(w.seen, *f); return nil }

func TestFirstPostCueWord(t *testing.T) {
	// Start at the first possible sample. The external fixture has no onset trim
	// in the device code. The built-in synthetic tone works without test assets.
	frames := []frame{tone(9), tone(5), tone(1)}
	if path := os.Getenv("JACOB_TEST_ONSET"); path != "" {
		b, err := os.ReadFile(path)
		if err != nil || len(b) == 0 || len(b)%2 != 0 {
			t.Fatal("first word fixture", err)
		}
		t.Log("samples", len(b)/2)
		frames = nil
		for len(b) > 0 {
			var chunk [1920]byte
			n := copy(chunk[:], b)
			b = b[n:]
			frames = append(frames, decodeFrame(chunk[:]))
		}
	}
	for _, first := range []bool{true, false} {
		w := &firstWord{frames: frames}
		p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
		e := engine{
			allowed: func() bool { return true },
			notice:  func(string) {},
			connect: func(context.Context) (link, error) { return p, nil },
			question: func(_ context.Context, cue cueMode) (capture, error) {
				initial := cue == firstCue
				if initial != first {
					t.Fatal("first cue")
				}
				return w, nil
			},
		}
		var anchor time.Time
		if !first {
			anchor = time.Now()
		}
		mode := nextCue
		if first {
			mode = firstCue
		}
		if err := e.input(t.Context(), anchor, mode); err != nil || !w.released {
			t.Fatal(err)
		}
		if len(p.seen) < len(frames) || !reflect.DeepEqual(frames, p.seen[:len(frames)]) {
			t.Fatal("missing or shifted first word")
		}
	}
}
func TestProbeDoesNotSearchLaterWords(t *testing.T) {
	for phrase, want := range map[string]bool{"Сирень. Какое слово?": true, "«СИРЕНЬ»": true, "Какое слово? Сирень.": false, "Ирень": false, "": false} {
		if probeMatches(phrase) != want {
			t.Fatal("first word check")
		}
	}
}
