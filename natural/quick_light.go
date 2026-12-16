package main

import (
	"context"
	"errors"
	"strings"
)

var errQuickLight = errors.New("verified light turn without cloud speech")

// Only a verified transition is allowed to bypass the spoken report.
// A read, partial reply, or matching but potentially stale state never does.
func (e *engine) lightControl(ctx context.Context, h *homeAPI, text string, quick bool) string {
	verified, other := false, false
	answer := h.control(ctx, text, func(code string) {
		e.notice(code)
		if strings.HasSuffix(code, "_VERIFIED") {
			verified = true
		} else {
			other = true
		}
	})
	e.quickVerified = quick && verified && !other
	return answer
}

// The next microphone starts after the local action, without an open player.
// Only this worker reads the old wire until it has seen the end of TTS, or
// fresh speech cancels it. It has no reference to the actuator or microphone.
type lightTail struct {
	cancel context.CancelFunc
	done   chan bool
}

func (e *engine) startLightTail(parent context.Context, receipt string) {
	ctx, cancel := context.WithCancel(parent)
	t := &lightTail{cancel, make(chan bool, 1)}
	e.pendingLight = t
	go func(w link) {
		defer close(t.done)
		for {
			select {
			case <-ctx.Done():
				return
			case ev, ok := <-w.Events():
				if !ok || ctx.Err() != nil {
					return
				}
				switch ev.Type {
				case "mcp":
					r, ok := w.(localReporter)
					if !ok || ev.RPC == nil || ev.RPC.Params.Name != receiptTool {
						return
					}
					if sent, err := r.report(ctx, ev, receipt); err != nil || !sent {
						return
					}
				case "tts":
					if ev.State == "stop" {
						t.done <- true
						return
					}
				}
			}
		}
	}(e.session)
}

// Join on every exit path. Only reuse a fully drained link. No new input
// can be sent while a reader for a previous turn is attached to that link.
func (e *engine) finishLightTail() bool {
	t := e.pendingLight
	if t == nil {
		return true
	}
	e.pendingLight = nil
	t.cancel()
	return <-t.done
}
