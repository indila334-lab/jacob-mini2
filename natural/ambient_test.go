package main

import (
	"context"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

// A deterministic synthetic signal with local correlation but no words.
// No recording or assumption about the owner's actual acoustic environment.
type roomNoise struct {
	seed uint32
	last float64
	at   int
}

func (n *roomNoise) next(mode string, strength float64) int16 {
	n.seed = 1664525*n.seed + 1013904223
	x := float64(int(n.seed>>16)-32768) / 32768
	n.at++
	switch mode {
	case "quiet":
		return 0
	case "hum":
		x = math.Sin(2*math.Pi*100*float64(n.at)/16000) + .3*math.Sin(2*math.Pi*200*float64(n.at)/16000)
	case "correlated":
		x += .43 * n.last
	case "lowpass":
		x = .36*x + .9*n.last
	case "white":
	default:
		panic(mode)
	}
	n.last = x
	return int16(math.Round(strength * x))
}

func roomFrames(word []int16, lead, tail int, mode string, strength float64) []frame {
	n := roomNoise{seed: 87}
	frames := make([]frame, lead+(len(word)+959)/960+tail)
	for i := range frames {
		for k := range frames[i] {
			p := (i-lead)*960 + k
			v := n.next(mode, strength)
			if p >= 0 && p < len(word) {
				v += word[p]
			}
			frames[i][k] = v
		}
	}
	return frames
}

func readSpeech(t *testing.T, path string, scale float64) []int16 {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil || len(raw) < 2 || len(raw)%2 != 0 {
		t.Fatal(path, err)
	}
	samples := make([]int16, len(raw)/2)
	for i := range samples {
		s := int16(uint16(raw[2*i]) | (uint16(raw[2*i+1]) << 8))
		samples[i] = int16(math.Round(float64(s) / scale))
	}
	return samples
}

type clockedSource struct{ *firstWord }

func (s *clockedSource) ReadFrame(ctx context.Context) (frame, error) {
	select {
	case <-ctx.Done():
		return frame{}, ctx.Err()
	case <-time.After(packetDuration):
		if s.sent >= len(s.frames) {
			return frame{}, fmt.Errorf("synthetic capture exhausted")
		}
		return s.firstWord.ReadFrame(ctx)
	}
}

func TestNoSpeechKeepsThirtySecondDeadline(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		for _, kind := range []string{"correlated", "lowpass", "hum"} {
			frames := roomFrames(nil, 0, 500, kind, 3)
			src := &clockedSource{&firstWord{frames: frames}}
			start := time.Now()
			time.Sleep(650 * time.Millisecond)
			e := engine{
				notice: func(string) {}, allowed: func() bool { return true },
				question: func(context.Context, cueMode) (capture, error) { return src, nil },
				connect: func(context.Context) (link, error) {
					t.Fatalf("%s created a false question at %s", kind, time.Since(start))
					return nil, nil
				},
			}
			if err := e.input(t.Context(), start, nextCue); err != errIdle || !src.released || time.Since(start) != followWindow {
				t.Fatal(kind, err, src.released, time.Since(start))
			}
		}
	})
}

func TestContinuousBackgroundEndToEnd(t *testing.T) {
	word := []int16{}
	for _, level := range []int16{4000, 2000, 1100, 1400, 3000, 3500, 2000, 900, 4500} {
		f := tone(level)
		word = append(word, f[:]...)
	}
	if path := os.Getenv("JACOB_TEST_ONSET"); path != "" {
		word = readSpeech(t, path, 1)
	}
	// Give the old detector the entire 62.64 seconds observed in a manual stop.
	frames := roomFrames(word, 0, 1044-(len(word)+959)/960, "correlated", 160)
	hits := 0
	for i := range frames {
		if frames[i].speechSlices() != 0 {
			hits++
		}
	}
	t.Log("candidate packets", hits, "of", len(frames))
	if hits < 900 {
		t.Fatal("fixture too easy")
	}
	src := &roomSource{&firstWord{frames: frames}, false}
	p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
	var events []string
	e := engine{
		notice: func(s string) { events = append(events, s) }, allowed: func() bool { return true },
		connect:  func(context.Context) (link, error) { return p, nil },
		question: func(context.Context, cueMode) (capture, error) { return src, nil },
	}
	err := e.input(t.Context(), time.Time{}, firstCue)
	t.Log("frames read", src.sent, "sent", len(p.seen), events)
	if err != nil || !src.released || p.stops != 1 || len(p.seen)*960 < len(word) || len(p.seen) > len(word)/960+38 ||
		!strings.Contains(strings.Join(events, " "), "END_PAUSE") || !reflect.DeepEqual(p.seen, frames[:len(p.seen)]) {
		t.Fatalf("no automatic stop or leading samples lost: %v", err)
	}
}

func TestRoomPhrases(t *testing.T) {
	root := os.Getenv("JACOB_VAD_PHRASES")
	if root == "" {
		t.Skip("external synthetic Russian phrases")
	}
	paths, err := filepath.Glob(filepath.Join(root, "*.s16"))
	if err != nil || len(paths) == 0 {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		mode          string
		scale, noises float64
	}{{"quiet", 1, 0}, {"quiet", 2000, 0}, {"correlated", 1, 320}, {"hum", 5, 160}, {"lowpass", 200, 6}} {
		failures, early, missing, worst, late := 0, 0, 0, 0, 0
		for i, path := range paths {
			samples := readSpeech(t, path, tc.scale)
			lead := []int{0, 14, 30}[i%3]
			frames := roomFrames(samples, lead, 55, tc.mode, tc.noises)
			src := &roomSource{&firstWord{frames: frames}, false}
			p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
			e := engine{
				notice: func(string) {}, allowed: func() bool { return true },
				connect:  func(context.Context) (link, error) { return p, nil },
				question: func(context.Context, cueMode) (capture, error) { return src, nil },
			}
			err := e.input(t.Context(), time.Time{}, firstCue)
			after := src.sent - lead - (len(samples)+959)/960
			start := src.sent - len(p.seen)
			if err != nil || !src.released || p.stops != 1 {
				failures++
			} else if after < 0 {
				early++
			} else if start > lead || !reflect.DeepEqual(p.seen, frames[start:src.sent]) {
				missing++
			} else if after > 40 {
				late++
			} else {
				worst = max(worst, after)
				continue
			}
			t.Logf("case=%s scale=%g %s err=%v first=%d lead=%d tail=%d", tc.mode, tc.scale, filepath.Base(path), err, start, lead, after)
		}
		t.Logf("mode=%s scale=1/%g count=%d failures=%d truncated=%d onset_loss=%d late=%d worst_tail=%dms", tc.mode, tc.scale, len(paths), failures, early, missing, late, 60*worst)
		if failures+early+missing+late != 0 {
			t.Fail()
		}
	}
}

func TestBackgroundReturningToDigitalSilence(t *testing.T) {
	frames := append(roomFrames(nil, 0, 45, "correlated", 18), make([]frame, 40)...)
	src := &roomSource{&firstWord{frames: frames}, false}
	if _, s, err := listen(t.Context(), src, time.Now()); err == nil || s.active || s.recovered {
		t.Fatal("background stopping triggered a question")
	}
}

func TestSoftLongSpeechAndBreaths(t *testing.T) {
	root := os.Getenv("JACOB_VAD_PHRASES")
	if root == "" {
		t.Skip("requires external synthetic speech")
	}
	var utterance []int16
	for i := range 4 {
		for _, name := range []string{"irina7", "dmitri7", "denis7", "ruslan7"} {
			utterance = append(utterance, readSpeech(t, filepath.Join(root, name+".s16"), 200)...)
			utterance = append(utterance, make([]int16, 3200+i*1600)...)
		}
	}
	if len(utterance) < 16000*63 {
		t.Fatal("short fixture")
	}
	utterance = utterance[:len(utterance)-8000]
	frames := roomFrames(utterance, 0, 70, "correlated", 5)
	src := &roomSource{&firstWord{frames: frames}, false}
	p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
	var events []string
	e := engine{
		notice: func(s string) {
			if s != "PULSE" {
				events = append(events, s)
			}
		}, allowed: func() bool { return true },
		connect:  func(context.Context) (link, error) { return p, nil },
		question: func(context.Context, cueMode) (capture, error) { return src, nil },
	}
	err := e.input(t.Context(), time.Time{}, firstCue)
	t.Log("speech + breaths", len(utterance)/16, "ms", events)
	if err != nil || !src.released || p.stops != 1 || len(p.seen)*960 < len(utterance) || !reflect.DeepEqual(p.seen, frames[:len(p.seen)]) {
		t.Fatal("long question clipped", err)
	}
}

func TestSpeechRightAtEndOfWait(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		word := []int16{}
		for i := 0; i < 5; i++ {
			f := tone(1)
			word = append(word, f[:]...)
		}
		frames := roomFrames(word, 0, 28, "quiet", 0)
		src := &clockedSource{&firstWord{frames: frames}}
		p := &probeWire{mockWire: &mockWire{events: make(chan event, 8)}}
		e := engine{notice: func(string) {}, allowed: func() bool { return true },
			connect:  func(context.Context) (link, error) { return p, nil },
			question: func(context.Context, cueMode) (capture, error) { return src, nil }}
		start := time.Now()
		time.Sleep(followWindow - 80*time.Millisecond)
		err := e.input(t.Context(), start, nextCue)
		if err != nil || !src.released || p.stops != 1 || time.Since(start) <= followWindow || len(p.seen) < 5 || !reflect.DeepEqual(p.seen[:5], frames[:5]) {
			t.Fatal("clipped late question", err)
		}
	})
}

func TestPauseOneWeakPacketOrReturningWord(t *testing.T) {
	for _, resumed := range []bool{false, true} {
		var s segment
		s.advance(.94, false)
		for i := 0; i < 19; i++ {
			if s.advance(.01, false) {
				t.Fatal("short pause")
			}
		}
		if s.advance(.4, false) {
			t.Fatal("cut possible new word")
		}
		if resumed {
			if s.advance(.39, false) || s.quiet != 0 {
				t.Fatal("did not preserve soft word")
			}
			for i := 0; i < 19; i++ {
				if s.advance(.01, false) {
					t.Fatal("did not reset pause for speech")
				}
			}
		}
		if !s.advance(.01, false) {
			t.Fatal("isolated weak packet reset pause")
		}
	}
}
