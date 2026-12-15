package main

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"
)

var (
	errLocal    = errors.New("command handled locally")
	errFinish   = errors.New("end by owner")
	errCloud    = errors.New("cloud disconnected")
	errCapture  = errors.New("capture")
	errRelease  = errors.New("release")
	errPlayback = errors.New("playback")
	errMuted    = errors.New("mute")
)

type engine struct {
	probe           *memoryProbe
	recoverLink     bool
	peer, limitPeer [32]byte
	local           func(context.Context, string) string
	question        func(context.Context, bool) (capture, error)
	checkFirst      bool
	wake            func(context.Context) error
	mic             func(context.Context, bool) (capture, error)
	speaker         func(context.Context) (player, error)
	connect         func(context.Context) (link, error)
	allowed         func() bool
	notice          func(string)
	memory          MemoryHooks
	session         link
}

// One voice exchange at a time. Never replay a possibly accepted request after
// losing the network. A lost idle connection can be replaced before sending PCM.
func (e *engine) drop() {
	if e.session != nil {
		e.session.Close()
		e.session = nil
	}
}
func (e *engine) connectTurn(ctx context.Context) error {
	if e.session != nil {
		select {
		case <-e.session.Events():
			e.disconnected("SOCKET_CLOSED")
		default:
		}
	}
	if e.session != nil {
		if e.session.Start(ctx) == nil {
			return nil
		}
		e.disconnected("SOCKET_CLOSED")
	}
	link, err := e.connect(ctx)
	if err != nil {
		return errCloud
	}
	e.session = link
	e.peerConnected()
	e.memory.restore(ctx, "")
	if link.Start(ctx) != nil {
		return errCloud
	}
	e.notice("CONNECTED")
	return nil
}

// read from a paced live PCM pipe. The small preroll is flushed first.
// A start or end marker never counts as a release or as a completed reply.
func (e *engine) input(ctx context.Context, last time.Time) (err error) {
	var src capture
	var openErr error
	if e.question != nil {
		src, openErr = e.question(ctx, last.IsZero())
		if last.IsZero() {
			last = time.Now()
		}
	} else {
		src, openErr = e.mic(ctx, !last.IsZero())
	}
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
	frames, seg, err := listen(ctx, src, last)
	if errors.Is(err, errIdle) {
		return errIdle
	}
	if err != nil {
		return errCapture
	}
	if !e.allowed() {
		return errMuted
	}
	if err = e.connectTurn(ctx); err != nil {
		return err
	}
	e.notice("QUESTION")
	for i := range frames {
		if !e.allowed() {
			return errMuted
		}
		if e.session.Send(ctx, &frames[i]) != nil {
			return errCloud
		}
	}
	for {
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
		if e.session.Send(ctx, &f) != nil {
			return errCloud
		}
		if seg.feed(&f) {
			if e.session.Stop(ctx) != nil {
				return errCloud
			}
			if seg.heard {
				e.notice("END_PAUSE")
			} else {
				e.notice("END_FALLBACK")
			}
			return nil
		}
		if seg.elapsed%time.Second == 0 {
			e.notice("PULSE")
		}
	}
}

func (e *engine) reply(ctx context.Context) (time.Time, error) {
	var zero time.Time
	var out player
	defer func() {
		if out != nil {
			out.Abort()
		}
	}()
	var decoder audioDecoder
	var question, receipt string
	var consulted, suppressed bool
	var answer strings.Builder
	var speaking, played bool
	// Per-event network inactivity, independent of how many turns were taken.
	watchdog := time.NewTimer(45 * time.Second)
	defer watchdog.Stop()
	progress := time.Now()
	for {
		select {
		case <-ctx.Done():
			return zero, ctx.Err()
		case <-watchdog.C:
			return zero, errCloud
		case ev, ok := <-e.session.Events():
			if !ok {
				return zero, errCloud
			}
			if !e.allowed() {
				return zero, errMuted
			}
			if ev.Type == "mcp" {
				if responder, ok := e.session.(localReporter); ok {
					result := receipt
					reading := ev.RPC != nil && ev.RPC.Params.Name == noteTool
					if reading {
						result = ""
						if e.probe.requested(question) {
							result = e.probe.cfg.Note
						}
					}
					sent, err := responder.report(ctx, ev, result)
					if err != nil {
						return zero, errCloud
					}
					if reading && sent && e.probe != nil {
						e.probe.shared = true
					} else if !reading {
						consulted = consulted || sent
					}
				}
				continue
			}
			if ev.audio != nil {
				if !speaking {
					return zero, errCloud
				}
				// Without a tool result the assistant has no evidence for a spoken
				// confirmation. Silence only that command's unsolicited speech.
				if receipt != "" && (!consulted || suppressed) {
					suppressed = true
					continue
				}
				raw, err := decoder.Decode(ev.audio)
				if err != nil {
					return zero, errCloud
				}
				if out == nil {
					out, err = e.speaker(ctx)
					if err != nil {
						return zero, errPlayback
					}
				}
				if out.Write(raw) != nil {
					return zero, errPlayback
				}
				played = true
			} else if ev.Type == "stt" && strings.TrimSpace(ev.Text) != "" {
				if question != "" || played || suppressed {
					continue
				}
				if e.checkFirst {
					e.checkFirst = false
					if probeMatches(ev.Text) {
						e.notice("PROBE_MATCH")
					} else {
						e.notice("PROBE_OTHER")
					}
				}
				if finishCommand(ev.Text) {
					return zero, errFinish
				}
				question = ev.Text
				e.notice("RECOGNIZED")
				if e.local != nil {
					receipt = e.local(ctx, question)
				}
			} else if ev.Type == "tts" {
				switch ev.State {
				case "start":
					if speaking {
						return zero, errCloud
					}
					speaking = true
					e.notice("SPEAKING")
				case "sentence_start":
					if (e.probe != nil || e.memory.consent()) && answer.Len()+len(ev.Text) < 65536 {
						if answer.Len() > 0 {
							answer.WriteByte(32)
						}
						answer.WriteString(ev.Text)
					}
				case "stop":
					if receipt != "" && !played {
						return time.Now(), errLocal
					}
					if !played || question == "" || !speaking {
						return zero, errCloud
					}
					if out.Drain() != nil {
						return zero, errPlayback
					}
					when := time.Now()
					if !e.allowed() {
						return zero, errMuted
					}
					e.notice("PLAYBACK_DRAINED")
					if e.probe != nil {
						e.checkMemory(question, answer.String())
					} else {
						e.memory.complete(ctx, Exchange{when, question, answer.String()})
					}
					return when, nil
				}
			} else {
				continue
			}
			watchdog.Reset(45 * time.Second)
			if time.Since(progress) > time.Second {
				progress = time.Now()
				e.notice("PULSE")
			}
		}
	}
}

func (e *engine) conversation(ctx context.Context) (int, error) {
	defer e.drop()
	var previous time.Time
	completed := 0
	for {
		if err := ctx.Err(); err != nil {
			return completed, err
		}
		if !e.allowed() {
			return completed, errMuted
		}
		e.notice(fmt.Sprintf("TURN_%d", completed+1))
		if e.wake != nil && previous.IsZero() {
			if err := e.wake(ctx); err != nil {
				return completed, err
			}
		}
		err := e.input(ctx, previous)
		if err == errIdle {
			e.notice("IDLE")
			return completed, nil
		}
		if e.retryNext(ctx, err) {
			previous = time.Now()
			continue
		}
		if err != nil {
			return completed, err
		}
		when, err := e.reply(ctx)
		if e.retryNext(ctx, err) {
			previous = time.Now()
			continue
		}
		if err == errLocal {
			e.notice("LOCAL_COMPLETED")
			previous = when
			continue
		}
		if err == errFinish {
			e.notice("FINISH_COMMAND")
			return completed, nil
		}
		if err != nil {
			return completed, err
		}
		if e.limitPeer != [32]byte{} && e.peer != [32]byte{} && e.peer != e.limitPeer {
			e.notice("NEW_SESSION_REPLIED")
			e.limitPeer = [32]byte{}
		}
		previous = when
		completed++
		e.notice(fmt.Sprintf("COMPLETED_%d", completed))
		if e.probe != nil && e.probe.done {
			e.notice("CHECK_COMPLETE")
			return completed, nil
		}
	}
}
