package main

import (
	"context"
	"strings"
	"time"
)

// Duo uses House's shared audio and local wake word, without a home client.
// This test is performed after cloud transcription. It suppresses Jacob's
// reply but cannot prevent transmission of a phrase in an open follow-up.
func aliceAddress(text string) bool {
	words := strings.Fields(strings.ToLower(text))
	return len(words) > 0 && strings.Trim(words[0], ".,:!?—-") == "алиса"
}

// A slow cloud stream must not leave the PCM subprocess waiting for bytes
// while its ALSA buffer runs dry. Keep a small, bounded lead. At a gap, drain
// only bytes already received, release output and start a fresh segment when
// more arrive. Never retry a write: a partial write might already be audible.
const (
	pcmSecond    = 48000 * 4
	leadBytes    = pcmSecond * 9 / 10
	segmentBytes = pcmSecond * 50 // the existing PCM helper caps a stream at 60s
)

type duoStats struct {
	DecodedMS int64
	DrainedMS int64
}
type duoOutput struct {
	received, drained int64

	ctx    context.Context
	cancel context.CancelFunc
	blocks chan []byte
	done   chan struct{}
	err    error
	stage  string
}

func newDuoOutput(parent context.Context, open func(context.Context) (player, error)) *duoOutput {
	ctx, cancel := context.WithCancel(parent)
	p := &duoOutput{ctx: ctx, cancel: cancel, blocks: make(chan []byte, 24), done: make(chan struct{})}
	go func() {
		defer close(p.done)
		p.err = p.stream(open)
	}()
	return p
}

func (p *duoOutput) Write(b []byte) error {
	if len(b) == 0 || len(b) > pcmSecond*120/1000 || len(b)%4 != 0 {
		return errPlayback
	}
	p.received += int64(len(b))
	// The Opus decoder reuses the PCM slice.
	select {
	case <-p.ctx.Done():
		return p.ctx.Err()
	case <-p.done:
		return errPlayback
	case p.blocks <- append([]byte(nil), b...):
		return nil
	}
}
func (p *duoOutput) Drain() error {
	close(p.blocks)
	<-p.done
	return p.err
}
func (p *duoOutput) Abort() { p.cancel(); <-p.done }

func (p *duoOutput) stream(open func(context.Context) (player, error)) error {
	for {
		select {
		case <-p.ctx.Done():
			return p.ctx.Err()
		case first, ok := <-p.blocks:
			if !ok {
				return nil
			}
			if err := p.segment(first, open); err != nil {
				return err
			}
		}
	}
}
func (p *duoOutput) segment(first []byte, open func(context.Context) (player, error)) error {
	prefix := make([]byte, 0, leadBytes+pcmSecond*120/1000)
	prefix = append(prefix, first...)
	timer := time.NewTimer(1200 * time.Millisecond)
	defer timer.Stop()
fill:
	for len(prefix) < leadBytes {
		select {
		case <-p.ctx.Done():
			return p.ctx.Err()
		case <-timer.C:
			break fill
		case b, ok := <-p.blocks:
			if !ok {
				break fill
			}
			prefix = append(prefix, b...)
		}
	}
	if err := p.ctx.Err(); err != nil {
		return err
	}
	out, err := open(p.ctx)
	if err != nil {
		p.stage = "OPEN"
		return err
	}
	defer out.Abort()
	written := 0
	b := prefix
	for {
		if err := p.ctx.Err(); err != nil {
			return err
		}
		if err := out.Write(b); err != nil {
			p.stage = "WRITE"
			return err
		}
		written += len(b)
		if written >= segmentBytes {
			break
		}
		select {
		case b = <-p.blocks:
		default:
			b = nil
		}
		if len(b) == 0 {
			break
		}
	}
	if err := out.Drain(); err != nil {
		p.stage = "DRAIN"
		return err
	}
	p.drained += int64(written)
	return nil
}

// Read counters only after the output worker has joined. No sample data,
// transcript or session identifier is added to the receipt.
type duoMeasured struct {
	*duoOutput
	stats *duoStats
}

func (p *duoMeasured) report() {
	p.stats.DecodedMS = p.received / (pcmSecond / 1000)
	p.stats.DrainedMS = p.drained / (pcmSecond / 1000)
}
func (p *duoMeasured) Drain() error {
	err := p.duoOutput.Drain()
	p.report()
	return err
}
func (p *duoMeasured) Abort() {
	p.duoOutput.Abort()
	p.report()
}
func (p *duoOutput) playbackStage() string { return p.stage }
