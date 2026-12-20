package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Receipts are private, small, and separate from optional diagnostics. No PCM,
// STT, generated speech, account identifiers or credentials go into them.
type outcome struct {
	Run           string `json:"run"`
	Release       string `json:"release"`
	Turns         int    `json:"turns"`
	Reason        string `json:"end"`
	Finished      string `json:"finished_utc"`
	Trigger       string `json:"trigger"`
	Cue           string `json:"cue"`
	Frame         string `json:"first_frame"`
	Probe         string `json:"probe"`
	LightChanges  string `json:"light_changes"`
	ExtraChanges  int    `json:"extra_changes"`
	Volume        bool   `json:"volume"`
	ContextLimits int    `json:"context_limits"`
	NewSessions   int    `json:"new_sessions"`
	OtherEnds     int    `json:"other_ends"`
	AfterLimit    int    `json:"after_limit"`
	Check         string `json:"check"`
}

func atomicFile(path string, data []byte) error {
	if err := os.WriteFile(path+".tmp", data, 0600); err != nil {
		return err
	}
	return os.Rename(path+".tmp", path)
}

type progress struct {
	talk                         bool
	voice                        []string
	limits, changes, ends, after int
	check                        string
	mu                           sync.Mutex
	dir                          string
	serial                       int64
	end                          string
	trigger                      string
	cue, delay, probe            string
	light                        [6]bool
	extra                        int
	volume                       bool
	actions                      []string
}

// Timing and the keyword score are diagnostic only. No raw text, device
// identifiers, audio or absolute loudness pass through this allowlist.
const numberedGroup = `GROUP[1-9][0-9]{0,3}`

var numericVoice = regexp.MustCompile(`^(INPUT_MS=[0-9]{1,12},[0-9]{1,12},[0-9]{1,12}|NAME_PEAK=-?[0-9]{1,4}\.[0-9]{2}|SWITCH_RESULT=(` + numberedGroup + `|LAMP|BACKLIGHT2?|OTHER|STRIPS|LAMP_AND_BACKLIGHT)_(ON|OFF),(GROUP|DEVICES)(,[0-9]{1,4}){5},(OK|OFFLINE|UNREACHABLE|BUSY|NOTFOUND|POWER|MIXED|FORBIDDEN|INVALID|DECLINED|MALFORMED|MISSING|UNEXPECTED))$`)
var groupAction = regexp.MustCompile(`^` + numberedGroup + `_(ON|OFF)_(VERIFIED|ALREADY|ACKNOWLEDGED|PARTIAL|UNCONFIRMED|GROUP_CHANGED|UNBOUND|(ACTION_|CHECK_)?(OFFLINE|AUTH|RATE_LIMIT|FORMAT|UNKNOWN|MISMATCH|NOT_FOUND|NETWORK|UNAVAILABLE|API_ERROR|REJECTED|BLOCKED))$`)

func (p *progress) notice(event string) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.serial++
	_ = atomicFile(filepath.Join(p.dir, "pulse"), []byte(fmt.Sprintln(p.serial)))
	if event == "PULSE" {
		return
	}
	if event == "ARMED" && !p.talk {
		p.trigger, p.end, p.cue, p.delay, p.probe = "", "", "", "", ""
		p.limits, p.changes, p.ends, p.after = 0, 0, 0, 0
		p.check = ""
		p.light = [6]bool{}
		p.extra = 0
		p.volume = false
		p.actions = nil
	}
	// Short allowlist in private tmpfs so quick transitions survive phone
	// polling. Never include event bodies, account IDs, device names or audio.
	voice := numericVoice.MatchString(event)
	numbered := groupAction.MatchString(event)
	if (strings.HasPrefix(event, "SWITCH_RESULT=") && !voice) || (strings.HasPrefix(event, "GROUP") && !numbered) {
		return
	}
	switch event {
	case "TALK_WAIT_NAME", "TALK_STOP", "FRESH_QUESTION", "HEARD_ON", "HEARD_OFF", "HEARD_QUESTION", "HEARD_STOP", "HEARD_EXTRA", "HEARD_LAMP", "HEARD_VERB", "HEARD_OTHER",
		"LIGHT_READ_ONLY", "LIGHT_FAST", "LIGHT_NEW_LINK", "LIGHT_CLARIFY", "STRIP_REPLY_MISMATCH", "RING_ON", "CUE_TAIL_HELD", "WAIT_CANCELLED", "SESSION_CHANGED", "WAIT_NEW_QUESTION", "CONTEXT_LIMIT_EXPLICIT", "NEW_SESSION_REPLIED",
		"NAME", "NAME_SHIFTED", "BUTTON", "CUE_NOTES", "CUE_LED", "CUE_TERMINAL", "REINVITE",
		"QUESTION", "ISOLATED_TICKS", "END_PAUSE", "END_FALLBACK", "END_BUTTON", "RECOGNIZED",
		"EMPTY_STT", "MISSING_STT", "AUDIO_BEFORE_STT", "EMPTY_REPLY", "SPEAKING", "PLAYBACK_DRAINED",
		"LINK_REUSED", "CONNECT_FAILED", "START_FAILED", "SEND_FAILED", "STOP_FAILED",
		"REPLY_TIMEOUT", "AUDIO_DECODE_FAILED", "AUDIO_OUT_OF_ORDER", "DUPLICATE_TTS_START",
		"TOOL_WRITE_FAILED", "UNEXPECTED_IDLE_EVENT", "SOCKET_CLOSED",
		"SERVER_ERROR", "SERVER_GOODBYE", "SERVER_NEW_HELLO", "PROBE_MATCH", "PROBE_OTHER":
		voice = true
	}
	if voice {
		p.voice = append(p.voice, fmt.Sprintf("VOICE %d %s", p.serial, event))
		if len(p.voice) > 24 {
			p.voice = p.voice[1:]
		}
		_ = atomicFile(filepath.Join(p.dir, "voice"), []byte(strings.Join(p.voice, "\n")+"\n"))
	}
	switch event {
	case "CONTEXT_LIMIT_EXPLICIT":
		p.limits++
	case "SESSION_CHANGED":
		p.changes++
	case "SERVER_GOODBYE", "SERVER_ERROR", "SOCKET_CLOSED", "SERVER_NEW_HELLO":
		p.ends++
	case "NEW_SESSION_REPLIED":
		p.after++
	case "CHECK_NATIVE", "CHECK_BRIDGE":
		_ = atomicFile(filepath.Join(p.dir, "check-mode"), []byte(event+"\n"))
		return
	}
	if strings.HasPrefix(event, "MEMORY_") || strings.HasPrefix(event, "NOTE_") {
		p.check = event
		_ = atomicFile(filepath.Join(p.dir, "check"), []byte(event+"\n"))
		return
	}
	if event == "WAIT_NEW_QUESTION" || event == "CONTEXT_LIMIT_EXPLICIT" || event == "NEW_SESSION_REPLIED" || event == "SESSION_CHANGED" {
		_ = atomicFile(filepath.Join(p.dir, "session"), []byte(fmt.Sprintf("SESSION %d %s\n", p.serial, event)))
	}
	if numbered || strings.HasPrefix(event, "LAMP_") || strings.HasPrefix(event, "BACKLIGHT_") || strings.HasPrefix(event, "BACKLIGHT2_") || strings.HasPrefix(event, "OTHER_") || strings.HasPrefix(event, "VOLUME_") || strings.HasPrefix(event, "ALARM_") {
		// The receipt keeps its original aggregate count. ALREADY and
		// PARTIAL do not prove a transition, even with a complete readback.
		if numbered && strings.HasSuffix(event, "_VERIFIED") {
			p.extra++
		}
		switch event {
		case "LAMP_ON_VERIFIED":
			p.light[0] = true
		case "LAMP_OFF_VERIFIED":
			p.light[1] = true
		case "BACKLIGHT_ON_VERIFIED":
			p.light[2] = true
		case "BACKLIGHT_OFF_VERIFIED":
			p.light[3] = true
		case "BACKLIGHT2_ON_VERIFIED":
			p.light[4] = true
		case "BACKLIGHT2_OFF_VERIFIED":
			p.light[5] = true
		case "OTHER_ON_VERIFIED", "OTHER_OFF_VERIFIED":
			p.extra++
		case "VOLUME_VERIFIED":
			p.volume = true
		}
		if strings.HasPrefix(event, "VOLUME_VERIFIED=") {
			p.volume = true
		}
		p.actions = append(p.actions, fmt.Sprintf("ACTION %d %s", p.serial, event))
		if len(p.actions) > 8 {
			p.actions = p.actions[1:]
		}
		_ = atomicFile(filepath.Join(p.dir, "actions"), []byte(strings.Join(p.actions, "\n")+"\n"))
		return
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
	if event == "REQUEST_ON" || event == "REQUEST_OFF" || event == "REQUEST_CANCEL" || event == "IDLE" || event == "FINISH_COMMAND" || event == "CHECK_COMPLETE" {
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
	bits := []byte("000000")
	for i, v := range p.light {
		if v {
			bits[i] = '1'
		}
	}
	b, e := json.Marshal(outcome{Run: run, Release: release, Turns: turns, Reason: p.end, Finished: time.Now().UTC().Format(time.RFC3339), Trigger: p.trigger, Cue: p.cue, Frame: p.delay, Probe: p.probe, LightChanges: string(bits), ExtraChanges: p.extra, Volume: p.volume,
		ContextLimits: p.limits, NewSessions: p.changes, OtherEnds: p.ends, AfterLimit: p.after, Check: p.check})
	if e != nil {
		return e
	}
	return atomicFile(filepath.Join(p.dir, "outcome.json"), append(b, '\n'))
}
func (e *engine) configureChandelier(cfg credentials) {
	if cfg.Chandelier {
		e.chandelier = true
		e.freshChandelier = cfg.FreshChandelier
		e.local = nil
		e.recoverLink = false
		e.checkFirst = false
	}
}

func execute(ctx context.Context, dir, run, release string, trial bool) int {
	cfg, err := loadCredentials(filepath.Join(dir, "client.json"))
	if err != nil {
		return 2
	}
	if cfg.FreshChandelier && !cfg.Chandelier {
		return 2
	}
	if cfg.Chandelier && (!trial || cfg.Home != nil || cfg.Probe != nil || cfg.QuickLight) {
		return 2
	}
	if cfg.Talk && (!trial || cfg.Home != nil || cfg.Probe != nil || cfg.QuickLight || cfg.Chandelier) {
		return 2
	}
	p := &progress{dir: dir, talk: cfg.Talk}
	d := device{dir: dir, notice: p.notice}
	e := engine{
		recoverLink: true,
		mic:         d.openMic, speaker: d.openPlayer, allowed: unmuted, notice: p.notice,
		connect: func(ctx context.Context) (link, error) { return dial(ctx, cfg) },
		memory:  MemoryHooks{Identity: Identity{Agent: "mini2-red"}},
	}
	home := homeClient(cfg.Home, unmuted)
	if home != nil {
		home.observe = p.notice
	}
	volume := &mixer{run: runAmixer}
	padCtx, padCancel := context.WithCancel(ctx)
	defer padCancel()
	go volume.watchPad(padCtx, p.notice)
	e.local = func(c context.Context, text string) string {
		if !unmuted() || c.Err() != nil {
			return ""
		}
		if s := volume.control(c, text, p.notice); s != "" {
			return s
		}
		if cfg.Talk {
			return ""
		}
		return e.lightControl(c, home, text, cfg.QuickLight && trial)
	}
	e.wake = e.awaitName
	e.question = d.openQuestion
	e.waitButton = func() waitPad {
		if pad := findButton(); pad != noButton {
			return pad
		}
		return nil
	}
	e.talk = cfg.Talk
	e.checkFirst = trial && cfg.Probe == nil && !cfg.Talk
	e.configureChandelier(cfg)
	if cfg.Probe != nil {
		e.probe = &memoryProbe{cfg: *cfg.Probe}
		if cfg.Probe.Mode == "native" {
			p.notice("CHECK_NATIVE")
		} else {
			p.notice("CHECK_BRIDGE")
		}
		e.local = nil
		e.recoverLink = false
		e.waitButton = nil
	}
	for {
		if !unmuted() {
			p.notice("MUTED")
			return 4
		}
		turns, err := e.runDialogues(ctx)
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
		if cfg.Chandelier && !unmuted() {
			return 4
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
	if len(os.Args) == 5 && (os.Args[1] == "home-lights" || os.Args[1] == "duo") && os.Getenv("JACOB_OWNER") == "mini2-house" {
		ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
		code := houseAgent(ctx, os.Args[2], os.Args[3], os.Args[4], os.Args[1] == "duo")
		cancel()
		os.Exit(code)
	}
	if len(os.Args) != 5 || (os.Args[1] != "trial" && os.Args[1] != "serve") || os.Getenv("JACOB_OWNER") != "mini2-natural" {
		os.Exit(2)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	code := execute(ctx, os.Args[2], os.Args[3], os.Args[4], os.Args[1] == "trial")
	cancel()
	os.Exit(code)
}
