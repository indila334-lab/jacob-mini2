package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"strings"

	"github.com/coder/websocket"
)

// Error classification accepts only explicit, machine-readable reasons on
// server control frames. Never infer token exhaustion from a quiet connection,
// a reconnect, a new ID, a particular turn count or words the assistant says.
func endSignal(kind string, data []byte) string {
	switch kind {
	case "error", "alert", "goodbye":
		var control struct {
			Code, Reason, Error, Payload json.RawMessage
		}
		_ = json.Unmarshal(data, &control)
		candidates := []json.RawMessage{control.Code, control.Reason, control.Error}
		for _, field := range []json.RawMessage{control.Error, control.Payload} {
			var value struct{ Code, Type, Reason json.RawMessage }
			if json.Unmarshal(field, &value) == nil {
				candidates = append(candidates, value.Code, value.Type, value.Reason)
			}
		}
		for _, raw := range candidates {
			var code string
			if json.Unmarshal(raw, &code) != nil {
				continue
			}
			switch strings.ToLower(code) {
			case "context_length_exceeded", "max_context_length_exceeded", "context_window_exceeded", "context_overflow", "context_limit_reached", "context_window_full":
				return "CONTEXT_LIMIT_EXPLICIT"
			}
		}
		if kind == "goodbye" {
			return "SERVER_GOODBYE"
		}
		return "SERVER_ERROR"
	case "hello":
		return "SERVER_NEW_HELLO"
	}
	return ""
}

type observedLink interface {
	peerHash() [32]byte
	endReason() string
}

func (w *wire) peerHash() [32]byte { return sha256.Sum256([]byte(w.id)) }
func (w *wire) endReason() string {
	if s, ok := w.reason.Load().(string); ok {
		return s
	}
	return ""
}

func (w *wire) finishSession() bool {
	// A successful close handshake is required for the controlled memory probe.
	// Never infer that a server destroyed its history from TCP closure alone.
	success := false
	w.once.Do(func() {
		defer w.cancel()
		success = w.ws.Close(websocket.StatusNormalClosure, "") == nil
	})
	return success
}

func (e *engine) peerConnected() {
	link, ok := e.session.(observedLink)
	if !ok {
		return
	}
	id := link.peerHash()
	if e.peer != [32]byte{} {
		if id != e.peer {
			e.notice("SESSION_CHANGED")
		} else {
			e.notice("SESSION_REUSED")
		}
	}
	e.peer = id
}

func (e *engine) disconnected(fallback string) string {
	reason := ""
	if link, ok := e.session.(observedLink); ok {
		reason = link.endReason()
	}
	if reason == "" {
		reason = fallback
	}
	if reason != "" {
		e.notice(reason)
	}
	if reason == "CONTEXT_LIMIT_EXPLICIT" {
		e.limitPeer = e.peer
	}
	e.drop()
	return reason
}

// Only starts the *next* acquisition. The old source has returned its release
// receipt, any active player has been stopped and no previous PCM is retained.
func (e *engine) retryNext(ctx context.Context, err error) bool {
	if err != errCloud || !e.recoverLink || ctx.Err() != nil || !e.allowed() {
		return false
	}
	reason := e.failure
	if reason == "" {
		reason = "SOCKET_CLOSED"
	}
	e.disconnected(reason)
	e.notice("WAIT_NEW_QUESTION")
	return true
}
