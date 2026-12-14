package main

import (
	"context"
	"time"
)

// The private provider owns retention, consent, encryption and deletion.
// Agent and Speaker are durable owner-chosen scopes, never websocket IDs.
type Identity struct{ Agent, Speaker string }
type Exchange struct {
	Completed        time.Time
	Question, Answer string
}
type Recollection struct {
	Text string
	When time.Time
}
type Memory interface {
	Recall(context.Context, Identity, string) ([]Recollection, error)
	Store(context.Context, Identity, Exchange) error
}
type ContextRestorer interface {
	Restore(context.Context, Identity, []Recollection) error
}
type MemoryHooks struct {
	Identity Identity
	Backend  Memory
	Restorer ContextRestorer
}

func (m MemoryHooks) restore(ctx context.Context, cue string) {
	if m.Backend == nil || m.Restorer == nil {
		return
	}
	c, cancel := context.WithTimeout(ctx, time.Second)
	defer cancel()
	if items, e := m.Backend.Recall(c, m.Identity, cue); e == nil && len(items) > 0 {
		_ = m.Restorer.Restore(c, m.Identity, items)
	}
}
func (m MemoryHooks) complete(ctx context.Context, x Exchange) {
	if m.Backend == nil {
		return
	}
	c, cancel := context.WithTimeout(ctx, time.Second)
	defer cancel()
	_ = m.Backend.Store(c, m.Identity, x)
}
