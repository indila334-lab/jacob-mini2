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
	meter            *activityMeter
	previousScore    float32
	nearDeadline     bool
	recovered        bool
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
	if s.meter != nil {
		return s.feedQuestion(f)
	}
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

// For post-cue questions, distinguish actual voice from persistent correlation
// in the microphone signal. There is no timer cutting off an active utterance.
// The original waveform is always sent, including the end-of-speech interval.
func (s *segment) feedQuestion(f *frame) bool {
	var mask uint64
	if !s.active {
		mask = f.speechSlices()
	}
	score := s.meter.measure(f)
	// Digital zero cannot contain speech, even while the RNN state decays.
	if *f == (frame{}) {
		score = 0
		// A very short syllable can end before the recurrent model has
		// accumulated enough evidence. Recover it, unmodified, from the
		// post-cue ring when the source returns to exact digital silence.
		// Deferred invitation packets never set recent.
		// Limit recovery to an isolated event that still fits entirely
		// inside the pre-roll. Ending a long run of noise isn't a word.
		if !s.active && s.recent&7 != 0 && s.recent>>(3*(preRoll-1)) == 0 {
			s.active, s.heard, s.recovered = true, true, true
			s.voicedFor = packetDuration
		}
	}
	// Keep the clock-boundary case where a first syllable has arrived but
	// its complete 32 ms inference window has not. Ignore steady background.
	lastChance := s.nearDeadline && !s.active && mask != 0 && s.recent&0x1ff == 0
	s.recent = s.recent<<3 | mask
	return s.advance(score, lastChance)
}

func (s *segment) advance(score float32, lastChance bool) bool {
	// A single ambiguous block during an existing pause must not keep
	// resetting the full 1.2 s countdown. At its very end, wait one more
	// packet to distinguish resumed soft speech from a lone fluctuation.
	const start, keep = .50, .35
	voice := lastChance || score >= start || (score >= keep &&
		((s.active && s.quiet == 0) || s.previousScore >= keep))
	s.previousScore = score
	if voice {
		s.heard, s.active = true, true
		s.voicedFor += packetDuration
		s.quiet = 0
	} else if s.active {
		s.quiet += packetDuration
	}
	if s.active {
		s.elapsed += packetDuration
	}
	return s.heard && s.quiet >= pause && score < keep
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
		seg.meter = &activityMeter{}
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
		} else {
			seg.nearDeadline = time.Until(drained.Add(followWindow)) <= packetDuration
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
	// Never infer an exit from a question or quoted fragment. The name
	// variants are local to ending an active conversation, never to wake.
	parts := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
	if len(parts) == 3 && parts[0] == "спасибо" {
		parts = parts[1:]
	} else if len(parts) == 3 && parts[2] == "спасибо" {
		parts = parts[:2]
	}
	if len(parts) != 2 || strings.Contains(text, "?") {
		return false
	}
	if parts[1] == "разговор" && (parts[0] == "заверши" || parts[0] == "закончи") {
		return true
	}
	switch parts[0] {
	case "джейкоб", "джейков", "жейков", "жейкоб", "джекоб", "джеков", "чайков":
		return parts[1] == "закончили"
	}
	return false
}

// Optional, non-blocking observation in the owner trial. No transcript retained.
func probeMatches(text string) bool {
	words := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
	return len(words) > 0 && words[0] == "сирень"
}
