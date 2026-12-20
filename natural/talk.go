package main

import (
	"context"
	"errors"
	"strings"
)

var errReturnStock = errors.New("owner stopped talk mode")

func returnStockCommand(text string) bool {
	s := strings.Join(strings.Fields(strings.ToLower(text)), " ")
	switch strings.TrimRight(s, ".!") {
	case "верни алису", "джейкоб, верни алису", "джейкоб верни алису":
		return true
	}
	return false
}

// Only the explicit voice-only RAM launch re-arms within a trial. conversation
// drops its wire and releases all audio before returning. Do not retain the old
// transcript or replay a question across local wake cycles.
func (e *engine) runDialogues(ctx context.Context) (int, error) {
	if !e.talk {
		return e.conversation(ctx)
	}
	total := 0
	for {
		n, err := e.conversation(ctx)
		total += n
		if err == errReturnStock {
			e.notice("TALK_STOP")
			e.notice("FINISH_COMMAND")
			return total, nil
		}
		if err != nil {
			return total, err
		}
		if ctx.Err() != nil {
			return total, ctx.Err()
		}
		if !e.allowed() {
			return total, errMuted
		}
		e.emptyTail = false
		e.failure = ""
		e.notice("TALK_WAIT_NAME")
	}
}
