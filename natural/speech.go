package main

import (
	"context"
	"encoding/binary"
	"errors"
	"math"
	"math/bits"
	"strings"
	"time"
	"unicode"
)

const (
	packetDuration = 60 * time.Millisecond
	followWindow   = 30 * time.Second
	// Protect an activated wake with no classifiable question. No cap once speech starts.
	uncertainWake = 7200 * time.Millisecond
	pause         = 1200 * time.Millisecond
	preRoll       = 10
)

type frame [960]int16

func decodeFrame(b []byte) (f frame) {
	for i := range f {
		f[i] = int16(binary.LittleEndian.Uint16(b[2*i:]))
	}
	return
}

// Shape-based hint on individual 20 ms frames, never an RMS or gain gate.
// Remove DC, then test short-time correlation and pitch on the waveform.
// Scaling the same signal does not change either test. Digital silence
// produces no evidence even when the NoGate producer keeps writing PCM.
func speechShape(x []int16) bool {
	var mean float64
	for _, s := range x {
		mean += float64(s)
	}
	mean /= float64(len(x))
	var power, adj float64
	last := 0.0
	for _, s := range x {
		v := float64(s) - mean
		power += v * v
		adj += v * last
		last = v
	}
	if power == 0 {
		return false
	}
	if adj/power > 0.42 {
		return true
	}
	// Lag 2.5..12.5ms covers typical speech fundamentals and weak voiced tails.
	for lag := 40; lag <= 200; lag += 4 {
		var cross, a, b float64
		for i := lag; i < len(x); i += 2 {
			u, v := float64(x[i])-mean, float64(x[i-lag])-mean
			a += u * u
			b += v * v
			cross += u * v
		}
		if cross > 0.55*math.Sqrt(a*b) {
			return true
		}
	}
	return false
}

// Three decisions per packet. They are hints for pause detection only.
// The caller still sends every sample, including isolated and quiet sounds.
func (f *frame) speechSlices() uint64 {
	var mask uint64
	for i := 0; i < len(f); i += 320 {
		mask <<= 1
		if speechShape(f[i : i+320]) {
			mask |= 1
		}
	}
	return mask
}

type segment struct {
	onset, voicedFor time.Duration
	deferred         bool
	active           bool
	heard            bool
	sustained        bool
	recent           uint64
	elapsed, quiet   time.Duration
}

// Do not let one or two isolated 20 ms hits keep a finished input open.
// Require prior sustained speech, a full pause window, a clear leading edge
// and 300 ms of uninterrupted silence at the end. Closely spaced slices,
// including a very quiet word crossing packet boundaries, reset the pause.
func (s *segment) sparsePause() bool {
	const slices = pause / (20 * time.Millisecond)
	const window uint64 = (1 << slices) - 1
	if !s.sustained || s.elapsed < pause+packetDuration || s.quiet < 300*time.Millisecond {
		return false
	}
	mask := s.recent & window
	if mask>>(slices-6) != 0 {
		return false
	}
	switch bits.OnesCount64(mask) {
	case 1:
		return true
	case 2:
		return bits.Len64(mask)-1-bits.TrailingZeros64(mask) >= 6
	}
	return false
}

func (s *segment) feed(f *frame) bool {
	mask := f.speechSlices()
	s.recent = s.recent<<3 | mask
	if mask != 0 {
		s.sustained = s.sustained || s.recent&(s.recent>>1) != 0
		s.voicedFor += packetDuration
		s.active = true
		s.heard = true
		s.quiet = 0
	} else if s.active {
		s.quiet += packetDuration
	}
	if s.active {
		s.elapsed += packetDuration
	}
	if s.heard {
		return s.quiet >= pause || s.sparsePause()
	}
	return s.active && s.elapsed >= uncertainWake
}

// An independent deadline for onset, anchored to the player's verified drain.
// It is discarded before sending speech, including for a last-moment question.
type pcmReader interface {
	ReadFrame(context.Context) (frame, error)
}

var errIdle = errors.New("followup idle")

func listen(ctx context.Context, src pcmReader, drained time.Time) ([]frame, segment, error) {
	var seg segment
	follow := !drained.IsZero()
	wait := ctx
	if follow {
		var cancel context.CancelFunc
		wait, cancel = context.WithDeadline(ctx, drained.Add(followWindow))
		defer cancel()
	}
	ring := make([]frame, preRoll)
	next, count := 0, 0
	cue, hasCue := src.(interface{ cuePlayed() bool })
	for {
		if err := ctx.Err(); err != nil {
			return nil, seg, err
		}
		if follow && (wait.Err() != nil || !time.Now().Before(drained.Add(followWindow))) {
			return nil, seg, errIdle
		}
		f, err := src.ReadFrame(wait)
		if err != nil {
			if ctx.Err() != nil {
				return nil, seg, ctx.Err()
			}
			if follow && errors.Is(err, context.DeadlineExceeded) && !time.Now().Before(drained.Add(followWindow)) {
				return nil, seg, errIdle
			}
			return nil, seg, err
		}
		ring[next] = f
		next = (next + 1) % preRoll
		if count < preRoll {
			count++
		}
		// Only the two post-cue packets (120 ms) can defer a decision.
		// They are already in the 600 ms ring, so even an overlapping
		// first word travels untouched as soon as speech is detected.
		if follow && count <= 2 && hasCue && cue.cuePlayed() && invitationTail(&f) {
			seg.deferred = true
			seg.onset += packetDuration
			continue
		}
		// The first Rust source starts only after a real spotter event.
		if !follow {
			seg.active = true
		}
		seg.feed(&f)
		if !seg.active {
			seg.onset += packetDuration
		}
		if seg.active {
			frames := make([]frame, 0, count)
			for i := count; i > 0; i-- {
				frames = append(frames, ring[(next+preRoll-i)%preRoll])
			}
			return frames, seg, nil
		}
	}
}

func finishCommand(text string) bool {
	parts := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
	return len(parts) == 2 && parts[0] == "джейкоб" && parts[1] == "закончили"
}

// Optional, non-blocking observation in the owner trial. No transcript retained.
func probeMatches(text string) bool {
	words := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
	return len(words) > 0 && words[0] == "сирень"
}
