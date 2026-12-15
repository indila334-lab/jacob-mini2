package main

import (
	"context"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

// Optional corpus is synthetic, stays outside the repository. Fixture records
// contain the expected peak logit computed by the independent Python reader.
func TestKeywordReference(t *testing.T) {
	dir := os.Getenv("JACOB_TEST_CORPUS")
	if dir == "" {
		t.Skip("no external synthetic speech corpus")
	}
	body, err := os.ReadFile(filepath.Join(dir, "reference.json"))
	if err != nil {
		t.Fatal(err)
	}
	var examples []struct {
		Name     string
		Positive bool
		Score    float64
		Mode     string
	}
	if err = json.Unmarshal(body, &examples); err != nil || len(examples) == 0 {
		t.Fatal("reference", err)
	}
	type counts struct{ pos, hits, neg, falseAlarms, extraHits, extraAlarms int }
	stats := map[string]counts{}
	maxDifference := 0.
	for _, x := range examples {
		raw, e := os.ReadFile(filepath.Join(dir, x.Name))
		if e != nil || len(raw)%1920 != 0 {
			t.Fatal(x.Name, e)
		}
		match := newKeyword()
		peak := float32(-1000)
		detected := false
		for len(raw) >= 1920 {
			f := decodeFrame(raw[:1920])
			s := match.push(&f)
			peak = max(peak, s.primary)
			detected = detected || s.matched()
			raw = raw[1920:]
		}
		diff := math.Abs(float64(peak) - x.Score)
		maxDifference = max(maxDifference, diff)
		if diff > .025 || math.IsNaN(diff) || (peak > wakeLogit) != (x.Score > float64(wakeLogit)) {
			t.Fatalf("%s: %v vs %v", x.Name, peak, x.Score)
		}
		c := stats[x.Mode]
		if peak > wakeLogit && !detected {
			t.Fatal("lost original detection", x.Name)
		}
		if x.Positive {
			c.pos++
			if peak > wakeLogit {
				c.hits++
			} else if detected {
				c.extraHits++
			}
		} else {
			c.neg++
			if peak > wakeLogit {
				c.falseAlarms++
			} else if detected {
				c.extraAlarms++
			}
		}
		stats[x.Mode] = c
	}
	for kind, c := range stats {
		t.Logf("%s hits=%d+%d/%d false=%d+%d/%d", kind, c.hits, c.extraHits, c.pos, c.falseAlarms, c.extraAlarms, c.neg)
		if c.hits == 0 || c.falseAlarms == c.neg {
			t.Fatal("no discrimination")
		}
	}
	t.Logf("max absolute difference %v", maxDifference)
}

func TestKeywordDigitalSilenceAndGain(t *testing.T) {
	x, y := newKeyword(), newKeyword()
	var silence frame
	for i := 0; i < 30; i++ {
		if x.push(&silence).matched() {
			t.Fatal("silence")
		}
		y.push(&silence)
	}
	for i := 0; i < 40; i++ {
		var f, g frame
		for j := range f {
			u := float64(i*960+j) / 16000
			f[j] = int16(math.Round(45 * math.Sin(2*math.Pi*(180*u+200*u*u))))
			g[j] = f[j] * 256
		}
		a := x.push(&f)
		b := y.push(&g)
		if a.matched() != b.matched() || math.Abs(float64(a.primary-b.primary)) > 1.e-4 || math.Abs(float64(a.shifted-b.shifted)) > 1.e-4 {
			t.Fatal("gain dependent", a, b)
		}
	}
}

type matchAfter int

func (d *matchAfter) push(*frame) wakeScore {
	*d--
	if *d <= 0 {
		return wakeScore{primary: wakeLogit + 1}
	}
	return wakeScore{primary: -1}
}

func TestNameAlignment(t *testing.T) {
	for _, v := range []struct {
		primary, shifted float32
		want             bool
	}{
		{2.89, -1000, false}, {3, 4, false}, {3.01, -1000, true}, {2.89, 4.01, true},
	} {
		if (wakeScore{v.primary, v.shifted}).matched() != v.want {
			t.Fatal("primary / independent rescue", v)
		}
	}
	var a alignment
	cycle := func(x, y, z float32) bool {
		return (wakeScore{a.observe(0, x), max(a.observe(1, y), a.observe(2, z))}).matched()
	}
	if cycle(1, 6, -5) || cycle(2.89, -3, 6) || !cycle(2.89, -7, 4.5) {
		t.Fatal("two consecutive scores must come from the same offset")
	}
	if cycle(-2, 6, -2) || cycle(-3, -8, 6) || cycle(-1, 6, 6) || cycle(1, 6, 6) {
		t.Fatal("shifted evidence survived an inactive grid")
	}
}

type checkPlayer struct {
	t       *testing.T
	ownsMic *bool
	drained *int
	fail    bool
}

func (p *checkPlayer) Write(b []byte) error {
	if *p.ownsMic || len(b) == 0 {
		p.t.Fatal("played while capturing")
	}
	return nil
}
func (p *checkPlayer) Drain() error {
	if p.fail {
		return errPlayback
	}
	*p.drained++
	return nil
}
func (p *checkPlayer) Abort() {}

type testSource struct {
	*simulatedMic
	local bool
	owns  *bool
}

func (s *testSource) ReadFrame(ctx context.Context) (frame, error) {
	if s.local {
		return tone(7000), nil
	}
	return s.simulatedMic.ReadFrame(ctx)
}
func (s *testSource) Release() error { *s.owns = false; return s.simulatedMic.Release() }

type checkedWire struct {
	*mockWire
	t *testing.T
}

func (c *checkedWire) Send(ctx context.Context, f *frame) error {
	for _, x := range f {
		if x > 100 || x < -100 {
			c.t.Fatal("local stream escaped")
		}
	}
	return c.mockWire.Send(ctx, f)
}

func TestNamedConversation(t *testing.T) {
	for _, tc := range []struct {
		name                     string
		button, ackFail, cueFail bool
		want                     error
	}{
		{"voice", false, false, false, nil}, {"key", true, false, false, nil},
		{"local-ack", false, true, false, errRelease}, {"indicator-fallback", false, false, true, nil},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				mic, release := false, false
				question, drains, connections := 0, 0, 0
				wire := &checkedWire{&mockWire{events: make(chan event, 8), audio: makePacket(t)}, t}
				var events []string
				e := engine{
					allowed: func() bool { return true },
					notice:  func(s string) { events = append(events, s) },
					mic: func(ctx context.Context, follow bool) (capture, error) {
						if mic {
							t.Fatal("two sources")
						}
						mic = true
						m := &simulatedMic{released: &release, fail: !follow && tc.ackFail, frames: 3}
						if follow {
							question++
							if drains != question-1 {
								t.Fatal("missing reply drain", drains, question)
							}
							if question == 2 {
								wire.command = true
							}
						}
						return &testSource{m, !follow, &mic}, nil
					},
					speaker: func(context.Context) (player, error) {
						if mic || !release {
							t.Fatal("release was not confirmed")
						}
						return &checkPlayer{t, &mic, &drains, false}, nil
					},
					connect: func(context.Context) (link, error) {
						if drains != 0 || question != 1 {
							t.Fatal("dial before question")
						}
						connections++
						return wire, nil
					},
				}
				e.question = func(ctx context.Context, cue cueMode) (capture, error) {
					first := cue == firstCue
					if first != (question == 0) || !release {
						t.Fatal("incorrect source or missing ACK")
					}
					mode := "CUE_NOTES"
					if tc.cueFail {
						mode = "CUE_LED"
					}
					e.notice(mode)
					return e.mic(ctx, true)
				}
				match := matchAfter(14)
				e.wake = func(c context.Context) error {
					return e.localOnly(c, &match, func() bool { return tc.button }, tc.button)
				}
				turns, err := e.conversation(t.Context())
				if err != tc.want || mic {
					t.Fatal(turns, err, mic)
				}
				if err != nil {
					if turns != 0 || connections != 0 || wire.sent > 0 {
						t.Fatal("unconfirmed cue/ACK opened connection")
					}
					return
				}
				if turns != 1 || drains != 1 || connections != 1 || wire.stops != 2 || wire.sent == 0 || events[len(events)-1] != "FINISH_COMMAND" {
					t.Fatal(turns, drains, events)
				}
				trigger := "NAME"
				if tc.button {
					trigger = "BUTTON"
				}
				if !strings.Contains(strings.Join(events, " "), fmt.Sprintf("ARMED %s SOURCE_RELEASE_ACK CUE_", trigger)) {
					t.Fatal(events)
				}
			})
		})
	}
}

func TestMutedLocalSource(t *testing.T) {
	e := engine{allowed: func() bool { return false }}
	if err := e.localOnly(t.Context(), nil, nil, true); err != errMuted {
		t.Fatal(err)
	}

}

func TestChimeDoesNotShiftSilenceWindow(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		now := time.Now()
		time.Sleep(158 * time.Millisecond)
		mic := &simulatedMic{idle: true}
		_, _, err := listen(t.Context(), mic, now)
		if err != errIdle || time.Since(now) != 30*time.Second {
			t.Fatal(err, time.Since(now))
		}
	})
}

func TestWakeReceipt(t *testing.T) {
	p := &progress{dir: t.TempDir()}
	p.notice("ARMED")
	p.notice("NAME")
	p.notice("CUE_NOTES")
	p.notice("FIRST_FRAME_MS=33")
	p.notice("PROBE_MATCH")
	p.notice("FINISH_COMMAND")
	if err := p.save("run", "release", 1); err != nil {
		t.Fatal(err)
	}
	buf, err := os.ReadFile(filepath.Join(p.dir, "outcome.json"))
	if err != nil || !strings.Contains(string(buf), `"trigger":"NAME"`) {
		t.Fatal(err)
	}
	p.notice("ARMED")
	if p.save("run", "release", 2) == nil {
		t.Fatal("reused old trigger or end")
	}
}
