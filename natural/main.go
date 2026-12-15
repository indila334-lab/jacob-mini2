package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Receipts are private, small, and separate from optional diagnostics. No PCM,
// STT, generated speech, account identifiers or credentials go into them.
type outcome struct {
	Run      string `json:"run"`
	Release  string `json:"release"`
	Turns    int    `json:"turns"`
	Reason   string `json:"end"`
	Finished string `json:"finished_utc"`
	Trigger  string `json:"trigger"`
	Cue      string `json:"cue"`
	Frame    string `json:"first_frame"`
	Probe    string `json:"probe"`
}

func atomicFile(path string, data []byte) error {
	if err := os.WriteFile(path+".tmp", data, 0600); err != nil {
		return err
	}
	return os.Rename(path+".tmp", path)
}

type progress struct {
	mu                sync.Mutex
	dir               string
	serial            int64
	end               string
	trigger           string
	cue, delay, probe string
}

func (p *progress) notice(event string) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.serial++
	_ = atomicFile(filepath.Join(p.dir, "pulse"), []byte(fmt.Sprintln(p.serial)))
	if event == "PULSE" {
		return
	}
	if event == "ARMED" {
		p.trigger, p.end, p.cue, p.delay, p.probe = "", "", "", "", ""
	}
	switch event {
	case "CUE_LED", "CUE_TERMINAL", "CUE_NOTES":
		if p.cue == "" {
			p.cue = event
		}
		_ = atomicFile(filepath.Join(p.dir, "cue"), []byte(event+"\n"))
		return
	case "PROBE_MATCH", "PROBE_OTHER":
		p.probe = event
		return
	}
	if strings.HasPrefix(event, "FIRST_FRAME_MS=") {
		if p.delay == "" {
			p.delay = event
		}
		_ = atomicFile(filepath.Join(p.dir, "delay"), []byte(event+"\n"))
		return
	}
	if event == "NAME" || event == "BUTTON" {
		p.trigger = event
	}
	if event == "BUTTON_AVAILABLE" || event == "BUTTON_UNAVAILABLE" {
		_ = atomicFile(filepath.Join(p.dir, "button"), []byte(event+"\n"))
		return
	}
	if strings.HasPrefix(event, "BOUNDARY_TG006_BLOCKED ") {
		_ = atomicFile(filepath.Join(p.dir, "diagnostic"), []byte(event+"\n"))
		return
	}
	if event == "IDLE" || event == "FINISH_COMMAND" {
		p.end = event
	}
	_ = atomicFile(filepath.Join(p.dir, "state"), []byte(event+"\n"))
	if event == "ARMED" || event == "READY" {
		_ = atomicFile(filepath.Join(p.dir, "prompt"), []byte(fmt.Sprintf("%d %s\n", p.serial, event)))
	}
}
func (p *progress) save(run, release string, turns int) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.end == "" || turns < 1 || (p.trigger != "NAME" && p.trigger != "BUTTON") {
		return errors.New("incomplete")
	}
	b, e := json.Marshal(outcome{run, release, turns, p.end, time.Now().UTC().Format(time.RFC3339), p.trigger, p.cue, p.delay, p.probe})
	if e != nil {
		return e
	}
	return atomicFile(filepath.Join(p.dir, "outcome.json"), append(b, '\n'))
}
func execute(ctx context.Context, dir, run, release string, trial bool) int {
	cfg, err := loadCredentials(filepath.Join(dir, "client.json"))
	if err != nil {
		return 2
	}
	p := &progress{dir: dir}
	d := device{dir: dir, notice: p.notice}
	e := engine{
		mic: d.openMic, speaker: d.openPlayer, allowed: unmuted, notice: p.notice,
		connect: func(ctx context.Context) (link, error) { return dial(ctx, cfg) },
		memory:  MemoryHooks{Identity: Identity{Agent: "mini2-red"}},
	}
	e.wake = e.awaitName
	e.question = d.openQuestion
	e.checkFirst = trial
	for {
		if !unmuted() {
			p.notice("MUTED")
			return 4
		}
		turns, err := e.conversation(ctx)
		if ctx.Err() != nil {
			return 5
		}
		if err != nil {
			switch err {
			case errCloud:
				p.notice("OFFLINE")
				if !trial {
					// Re-arm without replaying speech. Redial when a new wake produces audio.
					select {
					case <-ctx.Done():
						return 5
					case <-time.After(time.Second):
						continue
					}
				}
			case errRelease:
				p.notice("SOURCE_RELEASE_FAILED")
			case errCapture:
				p.notice("CAPTURE_FAILED")
			case errPlayback:
				p.notice("PLAYBACK_FAILED")
			case errMuted:
				p.notice("MUTED")
			}
			return 6
		}
		if turns > 0 {
			if p.save(run, release, turns) != nil {
				return 7
			}
			if trial {
				return 0
			}
		} else if trial {
			return 8
		}
		p.notice("REARM")
	}
}

func main() {
	if len(os.Args) != 5 || (os.Args[1] != "trial" && os.Args[1] != "serve") || os.Getenv("JACOB_OWNER") != "mini2-natural" {
		os.Exit(2)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	code := execute(ctx, os.Args[2], os.Args[3], os.Args[4], os.Args[1] == "trial")
	cancel()
	os.Exit(code)
}
