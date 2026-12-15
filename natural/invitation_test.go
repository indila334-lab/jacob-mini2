package main

import (
	"context"
	"encoding/binary"
	"os"
	"reflect"
	"testing"
	"time"
)

// Simulate room reflections which arrive *after* the digital playback drain.
// No samples from the user's speaker or private recordings are used.
func ringTail(first bool, delay, divisor int) []frame {
	cue := invitation(first)
	last := len(cue) / 4
	frames := make([]frame, (delay+59)/60)
	for i := 0; i < delay*16; i++ {
		at := last - 3*(delay*16-i)
		if at >= 0 {
			frames[i/960][i%960] = int16(binary.LittleEndian.Uint16(cue[4*at:])) / int16(divisor)
		}
	}
	return frames
}

type roomSource struct {
	*firstWord
	notes bool
}

func (s *roomSource) cuePlayed() bool { return s.notes }
func (s *roomSource) ReadFrame(ctx context.Context) (frame, error) {
	if s.sent >= len(s.frames) {
		return frame{}, context.DeadlineExceeded
	}
	return s.firstWord.ReadFrame(ctx)
}

func TestInvitationTailAloneIsNotAQuestion(t *testing.T) {
	total, triggered := 0, 0
	for _, first := range []bool{false, true} {
		for _, gain := range []int{1, 4, 16} {
			for _, delay := range []int{10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 100, 120} {
				frames := ringTail(first, delay, gain)
				if reflect.DeepEqual(frames, make([]frame, len(frames))) {
					continue
				}
				total++
				src := &roomSource{&firstWord{frames: frames}, true}
				if _, seg, err := listen(t.Context(), src, time.Now()); err == nil || seg.active {
					triggered++
				}
			}
		}
	}
	t.Logf("synthetic tails triggering a question=%d/%d", triggered, total)
	if triggered > 0 || total == 0 {
		t.Fatal("echo fixtures did not remain idle")
	}
}

func TestFirstWordMixedWithInvitationTail(t *testing.T) {
	words := []frame{tone(1), tone(5), tone(11)}
	if path := os.Getenv("JACOB_TEST_ONSET"); path != "" {
		raw, err := os.ReadFile(path)
		if err != nil || len(raw) < 3840 {
			t.Fatal(err)
		}
		words = nil
		for len(raw) > 0 {
			var b [1920]byte
			n := copy(b[:], raw)
			raw = raw[n:]
			words = append(words, decodeFrame(b[:]))
		}
	}
	for _, first := range []bool{false, true} {
		for _, scale := range []int16{1, 10, 100, 1000} {
			mixed := append([]frame(nil), words...)
			for i := range mixed {
				for j, v := range mixed[i] {
					mixed[i][j] = v / scale
				}
			}
			if reflect.DeepEqual(mixed, make([]frame, len(mixed))) {
				continue
			}
			echo := ringTail(first, 108, 8)
			for i, x := range echo {
				for j, v := range x {
					mixed[i][j] += v
				}
			}
			end := append(append([]frame(nil), mixed...), make([]frame, int(pause/packetDuration))...)
			src := &roomSource{&firstWord{frames: end}, true}
			p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
			e := engine{
				allowed:  func() bool { return true },
				notice:   func(string) {},
				connect:  func(context.Context) (link, error) { return p, nil },
				question: func(context.Context, cueMode) (capture, error) { return src, nil },
			}
			if err := e.input(t.Context(), time.Time{}, firstCue); err != nil || !src.released || p.stops != 1 ||
				len(p.seen) < len(mixed) || !reflect.DeepEqual(p.seen[:len(mixed)], mixed) {
				t.Fatalf("first=%t gain=1/%d sent=%d expected>=%d %v", first, scale, len(p.seen), len(mixed), err)
			}
		}
	}
}

// A reflection is considered only where our own cue actually just played.
// No change for button/LED-only input, later sounds, or ongoing speech.
func TestInvitationGuardScope(t *testing.T) {
	for _, tc := range []struct {
		name   string
		notes  bool
		before int
	}{
		{"visual only", false, 0}, {"later signal", true, 2},
	} {
		t.Run(tc.name, func(t *testing.T) {
			frames := append(make([]frame, tc.before), ringTail(true, 50, 4)...)
			// A bare G5 tone isn't necessarily speech. End the tiny
			// synthetic input with digital silence so either the speech
			// model or short-syllable fallback can accept it. The cue
			// guard must not defer it in either case.
			frames = append(frames, frame{})
			s := &roomSource{&firstWord{frames: frames}, tc.notes}
			got, seg, err := listen(t.Context(), s, time.Now())
			if err != nil || !seg.active || seg.deferred || len(got) < len(frames)-1 || !reflect.DeepEqual(got, frames[:len(got)]) {
				t.Fatal("guard operated outside its window")
			}
		})
	}
	for _, gain := range []int16{1, 2, 7, 30, 3000} {
		f := tone(gain)
		src := &roomSource{&firstWord{frames: []frame{f}}, true}
		got, seg, err := listen(t.Context(), src, time.Now())
		if err != nil || seg.deferred || len(got) != 1 || got[0] != f {
			t.Fatal("unrelated onset blocked", gain)
		}
	}
}
