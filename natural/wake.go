package main

import (
	"context"
	"fmt"
	"time"
)

// TG-006 is a local keyword match only, never a question level test.
const wakeLogit float32 = 3.0

// The two extra alignments have more opportunities for a chance hit.
// This additional test can never veto a match on the original grid.
const shiftedLogit float32 = 4.0

type wakeScore struct{ primary, shifted float32 }

type wakeLimits struct{ primary, shifted float32 }

var naturalLimits = wakeLimits{wakeLogit, shiftedLogit}

// TG-006. Calibrated against the House 3 model only, see wake/README.md.
var houseLimits = wakeLimits{4, 5}

func (g wakeLimits) accepts(s wakeScore) bool { return s.primary > g.primary || s.shifted > g.shifted }
func (s wakeScore) matched() bool             { return naturalLimits.accepts(s) }

type spotter interface{ push(*frame) wakeScore }

func (e *engine) awaitName(ctx context.Context) error {
	button := findButton()
	defer button.close()
	d := newKeyword()
	if d == nil {
		return errCapture
	}
	return e.localOnly(ctx, newReadySpotter(d), button.pressed, button != noButton)
}

// A dedicated source with no link or credential interface. Even the last frame
// is discarded. The question uses a different child and different pipes.
func (e *engine) localOnly(ctx context.Context, d spotter, pressed func() bool, button bool) error {
	return e.localOnlyAt(ctx, d, pressed, button, naturalLimits)
}
func (e *engine) localOnlyAt(ctx context.Context, d spotter, pressed func() bool, button bool, limits wakeLimits) (err error) {
	if !e.allowed() {
		return errMuted
	}
	src, openErr := e.mic(ctx, false)
	if openErr != nil {
		return errCapture
	}
	defer func() {
		if src.Release() != nil {
			err = errRelease
		} else {
			e.notice("SOURCE_RELEASE_ACK")
		}
	}()
	armed := false
	best := float32(-1000)
	peak := best
	since := time.Now()
	for {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if !e.allowed() {
			return errMuted
		}
		f, readErr := src.ReadFrame(ctx)
		if readErr != nil {
			return errCapture
		}
		if !e.allowed() {
			return errMuted
		}
		if !armed {
			armed = true
			if button {
				e.notice("BUTTON_AVAILABLE")
			} else {
				e.notice("BUTTON_UNAVAILABLE")
			}
			e.notice("ARMED")
		}
		if pressed() {
			if peak > -1000 {
				e.notice(fmt.Sprintf("NAME_PEAK=%.2f", peak))
			}
			e.notice("BUTTON")
			return nil
		}
		value := d.push(&f)
		if value.matched() && !limits.accepts(value) {
			e.notice("WAKE_NEAR")
		}
		best = max(best, value.primary)
		peak = max(peak, value.primary)
		if limits.accepts(value) {
			if value.primary <= limits.primary {
				e.notice("NAME_SHIFTED")
			}
			e.notice("NAME")
			return nil
		}
		if time.Since(since) > 3*time.Second {
			if best > -1000 {
				e.notice(fmt.Sprintf("BOUNDARY_TG006_BLOCKED peak=%.2f required_gt=%.2f", best, limits.primary))
			}
			best = -1000
			since = time.Now()
		}
	}
}

// The original detector needs 48 spectral steps plus a second score.
// For the first 17 packets only, also compare against a quiet left context.
// Keep independent windows so no padded score affects a later decision.
type readySpotter struct {
	normal, initial *keyword
	packets         int
}

func newReadySpotter(normal *keyword) *readySpotter {
	initial := newKeyword()
	// The padded detector must share the same model, never its audio state.
	initial.weights = normal.weights
	var silence frame
	for i := 0; i < 16; i++ {
		initial.push(&silence)
	}
	return &readySpotter{normal: normal, initial: initial}
}

func (d *readySpotter) push(f *frame) wakeScore {
	regular := d.normal.push(f)
	if d.initial == nil {
		return regular
	}
	first := d.initial.push(f)
	d.packets++
	if d.packets == 17 {
		d.initial = nil
	}
	// Stricter only for partial windows. Synthetic calibration in TestNameAtReady.
	if first.primary > 6.5 {
		regular.primary = max(regular.primary, first.primary)
	}
	if first.shifted > 7.5 {
		regular.shifted = max(regular.shifted, first.shifted)
	}
	return regular
}
