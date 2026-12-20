package main

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"
)

var (
	errCenter       = errors.New("center button pressed")
	errNoSpeech     = errors.New("empty recognition")
	errEarlyAudio   = errors.New("audio arrived before chandelier request text")
	errNoTranscript = errors.New("no transcription before end of reply")
	errNoAnswer     = errors.New("no audio in reply")
	errLocal        = errors.New("command handled locally")
	errHandoff      = errors.New("one local request for the phone")
	errFinish       = errors.New("end by owner")
	errCloud        = errors.New("cloud disconnected")
	errCapture      = errors.New("capture")
	errRelease      = errors.New("release")
	errPlayback     = errors.New("playback")
	errMuted        = errors.New("mute")
)

type cueMode string

const (
	firstCue   cueMode = "--first"
	nextCue    cueMode = "--follow"
	quietRetry cueMode = "--retry"
)

type waitPad interface {
	pressed() bool
	close()
}

type engine struct {
	talk            bool
	chandelier      bool
	freshChandelier bool
	quickVerified   bool
	pendingLight    *lightTail
	waitButton      func() waitPad
	probe           *memoryProbe
	recoverLink     bool
	failure         string
	emptyTail       bool
	peer, limitPeer [32]byte
	local           func(context.Context, string) string
	question        func(context.Context, cueMode) (capture, error)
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
	e.finishLightTail()
	if e.session != nil {
		e.session.Close()
		e.session = nil
	}
}
func (e *engine) cloudFailure(reason string) error {
	e.failure = reason
	return errCloud
}

func (e *engine) connectTurn(ctx context.Context) error {
	e.failure = ""
	if !e.finishLightTail() {
		// New speech won the race. Never forward it into the old reply or
		// wait for that reply before acquiring the next question.
		e.disconnected("LIGHT_NEW_LINK")
	}
	// A standalone blank STT may have a trailing empty TTS envelope. It cannot
	// authorize any action or end the next turn. Drain only known idle markers.
	tail := e.emptyTail
	e.emptyTail = false
idle:
	for e.session != nil {
		select {
		case ev, ok := <-e.session.Events():
			if !ok {
				e.disconnected("SOCKET_CLOSED")
				break idle
			}
			if tail && ev.audio == nil && ((ev.Type == "stt" && strings.TrimSpace(ev.Text) == "") ||
				(ev.Type == "tts" && (ev.State == "start" || ev.State == "stop"))) {
				continue
			}
			e.disconnected("UNEXPECTED_IDLE_EVENT")
		default:
			break idle
		}
	}
	if e.session != nil {
		if e.session.Start(ctx) == nil {
			e.notice("LINK_REUSED")
			return nil
		}
		e.disconnected("START_FAILED")
	}
	link, err := e.connect(ctx)
	if err != nil {
		return e.cloudFailure("CONNECT_FAILED")
	}
	e.session = link
	e.peerConnected()
	e.memory.restore(ctx, "")
	if link.Start(ctx) != nil {
		return e.cloudFailure("START_FAILED")
	}
	e.notice("CONNECTED")
	return nil
}

// read from a paced live PCM pipe. The small preroll is flushed first.
// A start or end marker never counts as a release or as a completed reply.
func (e *engine) input(ctx context.Context, last time.Time, cue cueMode) (err error) {
	var src capture
	var openErr error
	if e.question != nil {
		src, openErr = e.question(ctx, cue)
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
	if seg.deferred {
		e.notice("CUE_TAIL_HELD")
	}
	if err == errCenter {
		return errCenter
	}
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
	sent := time.Duration(0)
	metrics := func() {
		e.notice(fmt.Sprintf("INPUT_MS=%d,%d,%d", seg.onset.Milliseconds(), sent.Milliseconds(), seg.voicedFor.Milliseconds()))
	}
	for i := range frames {
		if !e.allowed() {
			return errMuted
		}
		if e.session.Send(ctx, &frames[i]) != nil {
			return e.cloudFailure("SEND_FAILED")
		}
		sent += packetDuration
		if i == 0 {
			e.notice("QUESTION")
		}
	}
	for {
		if !e.allowed() {
			return errMuted
		}
		f, readErr := src.ReadFrame(ctx)
		if readErr == errCenter {
			// Only an explicit tap can finish a live input before its pause.
			if !e.allowed() {
				return errMuted
			}
			if e.session.Stop(ctx) != nil {
				return e.cloudFailure("STOP_FAILED")
			}
			metrics()
			e.notice("END_BUTTON")
			return nil
		}
		if readErr != nil {
			return errCapture
		}
		if !e.allowed() {
			return errMuted
		}
		if e.session.Send(ctx, &f) != nil {
			return e.cloudFailure("SEND_FAILED")
		}
		sent += packetDuration
		if seg.feed(&f) {
			if e.session.Stop(ctx) != nil {
				return e.cloudFailure("STOP_FAILED")
			}
			metrics()
			if seg.heard {
				if seg.quiet < pause {
					e.notice("ISOLATED_TICKS")
				}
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
	return e.replyForQuestion(ctx, "")
}

// House has already consumed and classified the first transcript. Continue
// this exact stream. Later transcripts cannot replace it or trigger actions.
func (e *engine) replyForQuestion(ctx context.Context, question string) (time.Time, error) {
	var zero time.Time
	var out player
	defer func() {
		if out != nil {
			out.Abort()
			if p, ok := out.(interface{ playbackStage() string }); ok && p.playbackStage() != "" && e.failure == "" {
				e.failure = "PCM_" + p.playbackStage()
			}
		}
	}()
	var decoder audioDecoder
	var receipt string
	var consulted, suppressed bool
	var answer strings.Builder
	var speaking, played, emptySTT bool
	// Per-event network inactivity, independent of how many turns were taken.
	watchdog := time.NewTimer(45 * time.Second)
	defer watchdog.Stop()
	// A fresh key descriptor cannot consume the press that ended the input.
	// Once STT or TTS arrives a tap cannot interrupt an action or an answer.
	var pad waitPad
	var taps <-chan time.Time
	if e.waitButton != nil {
		if pad = e.waitButton(); pad != nil {
			defer pad.close()
			tick := time.NewTicker(packetDuration)
			defer tick.Stop()
			taps = tick.C
		}
	}
	progress := time.Now()
	for {
		select {
		case <-ctx.Done():
			return zero, ctx.Err()
		case <-taps:
			if !e.allowed() {
				return zero, errMuted
			}
			if question != "" || emptySTT || speaking || played {
				taps = nil
				continue
			}
			if pad.pressed() && len(e.session.Events()) == 0 {
				return time.Now(), errCenter
			}
		case <-watchdog.C:
			if emptySTT && question == "" && !played {
				e.emptyTail = true
				return time.Now(), errNoSpeech
			}
			if e.chandelier && speaking {
				return zero, errNoTranscript
			}
			return zero, e.cloudFailure("REPLY_TIMEOUT")
		case ev, ok := <-e.session.Events():
			if !ok {
				if e.chandelier && emptySTT {
					return zero, errNoSpeech
				}
				if e.chandelier && speaking {
					return zero, errNoTranscript
				}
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
						return zero, e.cloudFailure("TOOL_WRITE_FAILED")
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
				if e.chandelier {
					return zero, errEarlyAudio
				}
				if !speaking {
					return zero, e.cloudFailure("AUDIO_OUT_OF_ORDER")
				}
				// Without a tool result the assistant has no evidence for a spoken
				// confirmation. Silence only that command's unsolicited speech.
				if receipt != "" && (!consulted || suppressed) {
					suppressed = true
					continue
				}
				raw, err := decoder.Decode(ev.audio)
				if err != nil {
					return zero, e.cloudFailure("AUDIO_DECODE_FAILED")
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
				if !played {
					e.notice("SPEAKING")
				}
				played = true
			} else if ev.Type == "stt" && strings.TrimSpace(ev.Text) == "" {
				if question == "" && !played {
					emptySTT = true
					// Some providers omit the empty start/stop envelope. Allow it to
					// arrive for one existing pause interval. This never times a user.
					watchdog.Reset(pause)
				}
				continue
			} else if ev.Type == "stt" {
				if question != "" || played || suppressed {
					continue
				}
				if e.chandelier {
					if ctx.Err() != nil {
						return zero, ctx.Err()
					}
					intent, hint := chandelierIntent(ev.Text)
					e.notice("RECOGNIZED")
					e.notice(hint)
					e.notice(intent)
					return zero, errHandoff
				}
				if e.checkFirst {
					e.checkFirst = false
					if probeMatches(ev.Text) {
						e.notice("PROBE_MATCH")
					} else {
						e.notice("PROBE_OTHER")
					}
				}
				if e.talk && returnStockCommand(ev.Text) {
					return zero, errReturnStock
				}
				if finishCommand(ev.Text) {
					return zero, errFinish
				}
				question = ev.Text
				e.notice("RECOGNIZED")
				if e.local != nil {
					e.quickVerified = false
					receipt = e.local(ctx, question)
					if e.quickVerified && receipt != "" {
						e.startLightTail(ctx, receipt)
						e.notice("LIGHT_FAST")
						return time.Now(), errQuickLight
					}
				}
			} else if ev.Type == "tts" {
				switch ev.State {
				case "start":
					if speaking && played {
						return zero, e.cloudFailure("DUPLICATE_TTS_START")
					}
					speaking = true
				case "sentence_start":
					if !suppressed && conflictsWithStrip(receipt, ev.Text) {
						suppressed = true
						e.notice("STRIP_REPLY_MISMATCH")
					}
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
					if played {
						if out.Drain() != nil {
							return zero, errPlayback
						}
						e.notice("PLAYBACK_DRAINED")
					}
					when := time.Now()
					if !e.allowed() {
						return zero, errMuted
					}
					if question == "" {
						if emptySTT {
							return when, errNoSpeech
						}
						return when, errNoTranscript
					}
					if !played {
						return when, errNoAnswer
					}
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
			if emptySTT && question == "" && !played {
				watchdog.Reset(pause)
			} else {
				watchdog.Reset(45 * time.Second)
			}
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
	cue := firstCue
	fresh := e.chandelier && e.freshChandelier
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
		err := e.input(ctx, previous, cue)
		cue = nextCue
		if err == errCenter {
			// No audio was sent. The old source has returned its release receipt.
			e.notice("REINVITE")
			previous = time.Now()
			continue
		}
		if err == errIdle {
			e.notice("IDLE")
			return completed, nil
		}
		if e.retryNext(ctx, err) {
			cue = quietRetry
			previous = time.Now()
			continue
		}
		if err != nil {
			return completed, err
		}
		when, err := e.reply(ctx)
		if e.chandelier {
			// A transcript, including a rejected one, is terminal.
			if err == errHandoff && ctx.Err() == nil && e.allowed() {
				return 1, nil
			}
			// Only a failed reply after a clean input release is eligible.
			// Close the wire before reopening the mic. Never replay old PCM.
			switch err {
			case errCloud:
				reason := e.failure
				if reason == "" {
					reason = e.disconnected("SOCKET_CLOSED")
				} else {
					e.notice(reason)
					e.drop()
				}
				if fresh && (reason == "SOCKET_CLOSED" || reason == "SERVER_ERROR" || reason == "REPLY_TIMEOUT") && ctx.Err() == nil && e.allowed() {
					fresh = false
					e.notice("FRESH_QUESTION")
					previous = time.Now()
					continue
				}
			case errNoSpeech:
				e.notice("EMPTY_STT")
			case errNoTranscript:
				e.notice("MISSING_STT")
			case errEarlyAudio:
				e.notice("AUDIO_BEFORE_STT")
			case errCenter:
				e.notice("WAIT_CANCELLED")
			case nil, errHandoff:
				return 0, errNoTranscript
			}
			return 0, err
		}
		if err == errCenter {
			// Close the old wire before a new acquisition so a late STT
			// cannot be mistaken for the next command. No automatic replay.
			e.drop()
			e.notice("WAIT_CANCELLED")
			previous = when
			continue
		}
		if e.retryNext(ctx, err) {
			cue = quietRetry
			previous = time.Now()
			continue
		}
		// An empty recognition is a finished input, not a finished dialogue
		// exchange. Take fresh PCM, keeping the open WebSocket and wake state.
		switch err {
		case errNoSpeech, errNoTranscript, errNoAnswer, errLocal:
			// No audio was heard. A new listening interval is still available,
			// but an unattended failed attempt must not ring indefinitely.
			if err != errLocal {
				cue = quietRetry
			}
			switch err {
			case errNoSpeech:
				e.notice("EMPTY_STT")
			case errNoTranscript:
				e.notice("MISSING_STT")
			case errNoAnswer:
				e.notice("EMPTY_REPLY")
			case errLocal:
				e.notice("LOCAL_COMPLETED")
			}
			previous = when
			continue
		}
		if err == errQuickLight {
			// A confirmed local turn, never a drained or after-limit voice reply.
			previous = when
			completed++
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
