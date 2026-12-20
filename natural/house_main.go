package main

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// Bounded, anonymous evidence. Latest result in each of the ten slots is
// independent, so a failed repeat cannot borrow a previous success.
type houseState struct {
	Run, Release, State, Last       string
	Audio                           *duoStats `json:",omitempty"`
	IssueAudio                      *duoStats `json:",omitempty"`
	LastIssue                       string    `json:",omitempty"`
	Serial, Turns, Missed           int
	Rows                            map[string]houseRow
	dir                             string
	WakeCount, ReplyCount, Answers  int
	Trigger, Cue                    string
	ArmedMS, InputMS, ReplyMS       int64
	armedAt, triggeredAt, waitingAt time.Time
}

func (s *houseState) notify(status string) {
	switch status {
	case "PLAYBACK_DRAINED":
		s.Answers++
		s.Last = "PLAYBACK_DRAINED"
	case "WAKE_NEAR":
		if s.State == "ARMED" && s.Last != "WAKE_NEAR" {
			s.Last = "WAKE_NEAR"
			s.Serial++
			s.save()
		}
		return
	case "ARMED":
		if s.Last == "WAKE_NEAR" {
			s.Last = ""
		}
		s.armedAt = time.Now()
	case "NAME", "NAME_SHIFTED", "BUTTON":
		if s.armedAt.IsZero() {
			return
		}
		if s.Last == "WAKE_NEAR" {
			s.Last = ""
		}
		s.Trigger = status
		s.WakeCount++
		s.triggeredAt = time.Now()
		s.ArmedMS = s.triggeredAt.Sub(s.armedAt).Milliseconds()
		s.armedAt = time.Time{}
		s.InputMS = 0
		s.Cue = "PENDING"
		status = "AWAKE"
	case "LISTENING":
		if !s.triggeredAt.IsZero() {
			s.InputMS = time.Since(s.triggeredAt).Milliseconds()
			s.triggeredAt = time.Time{}
		}
	case "WAIT_STT":
		s.waitingAt = time.Now()
	case "RECEIVED":
		if !s.waitingAt.IsZero() {
			s.ReplyMS = time.Since(s.waitingAt).Milliseconds()
			s.ReplyCount++
			s.waitingAt = time.Time{}
		}
	}
	switch status {
	case "SPEAKING", "PLAYBACK_DRAINED", "WAIT_ANSWER", "NO_ANSWER", "OUTPUT_FAILED", "AWAKE", "ARMED", "READY", "QUESTION", "END_PAUSE", "END_FALLBACK", "WAIT_STT", "FINISH", "MUTED", "STOPPED", "BINDINGS", "NO_CHANNEL", "CHANNEL_FORMAT", "NO_AUDIO", "NO_INPUT", "INPUT_LOST", "VOICE_ERROR", "UNCLEAR", "NO_STT", "TIMEOUT", "BUSY_AUDIO", "RECEIVED", "RESULT", "LOCAL_START", "LISTENING", "SENDING", "STOCK_LOST":
		s.State = status
		s.Serial++
		s.save()
		fallthrough
	case "PULSE":
		// Keep diagnostics bounded regardless of how long the owner waits.
		if s.dir != "" {
			_ = atomicFile(filepath.Join(s.dir, "pulse"), []byte(time.Now().UTC().Format(time.RFC3339Nano)))
		}
	}
}
func (s *houseState) save() {
	if s.dir == "" {
		return
	}
	b, err := json.Marshal(s)
	if err == nil {
		_ = atomicFile(filepath.Join(s.dir, "status.json"), append(b, '\n'))
	}
}
func (s *houseState) record(rows []houseRow) bool {
	s.Turns++
	all := len(rows) > 0
	for _, row := range rows {
		key := lightSubject([]string{row.Role}, row.On)
		row.Turn = s.Turns
		if row.Result == "OK" && !row.complete() {
			row.Result = "UNCONFIRMED"
		}
		s.Rows[key] = row
		all = all && row.complete()
	}
	s.Last = "RESULT"
	s.notify("RESULT")
	return all
}
func (s *houseState) miss(reason string) {
	s.Missed++
	s.LastIssue = reason
	s.IssueAudio = nil
	s.Last = reason
	s.notify(reason)
}

// Accept only the first STT of this turn. Never read a previous turn, generated
// response or tool call as a command. No retries of either speech or actions.
func houseTranscript(ctx context.Context, w link) (string, string) {
	timer := time.NewTimer(45 * time.Second)
	defer timer.Stop()
	for {
		select {
		case <-ctx.Done():
			return "", "STOPPED"
		case <-timer.C:
			return "", "TIMEOUT"
		case ev, ok := <-w.Events():
			if !ok {
				return "", "VOICE_ERROR"
			}
			if ev.Type == "stt" {
				if strings.TrimSpace(ev.Text) == "" {
					return "", "NO_STT"
				}
				return ev.Text, ""
			}
			if ev.Type == "tts" || ev.audio != nil || ev.RPC != nil {
				return "", "NO_STT"
			}
		}
	}
}

func houseUtterance(ctx context.Context, e *engine) (string, string) {
	if err := e.input(ctx, time.Now(), nextCue); err != nil {
		switch {
		case errors.Is(err, errIdle):
			return "", "IDLE"
		case errors.Is(err, errCloud):
			return "", "VOICE_ERROR"
		default:
			return "", "INPUT_LOST"
		}
	}
	e.notice("WAIT_STT")
	text, reason := houseTranscript(ctx, e.session)
	e.notice("RECEIVED")
	return text, reason
}

type houseLoop struct {
	state *houseState
	e     *engine
	api   *homeAPI
	bell  func(context.Context, bool, bool) bool
}

func (l *houseLoop) run(ctx context.Context) string {
	e, s := l.e, l.state
	needName, ok := true, true
	defer e.drop()
	for ctx.Err() == nil && e.allowed() {
		if needName {
			if err := e.wake(ctx); err != nil {
				return "NO_INPUT"
			}
			if ctx.Err() != nil || !e.allowed() {
				break
			}
		}
		played := l.bell(ctx, needName, ok)
		if needName {
			if played {
				s.Cue = "PLAYED"
			} else {
				s.Cue = "SCREEN"
			}
		}
		if !played {
			s.notify("BUSY_AUDIO")
		}
		if ctx.Err() != nil || !e.allowed() {
			break
		}
		needName = false
		text, why := houseUtterance(ctx, e)
		if ctx.Err() != nil || !e.allowed() {
			break
		}
		if why != "" {
			e.drop()
		}
		switch why {
		case "IDLE":
			needName = true
			ok = true
			continue
		case "INPUT_LOST":
			return why
		case "": // A new transcript is available.
		default:
			s.miss(why)
			ok = false
			continue
		}
		finish := houseFinish(text)
		if l.api == nil && (finish || aliceAddress(text)) {
			e.drop()
			needName, ok = true, true
			continue
		}
		if finish {
			return "FINISH"
		}
		var roles []string
		var on bool
		if l.api != nil {
			roles, on = houseIntent(l.api.cfg, text)
		}
		if l.api == nil || (len(roles) == 0 && !unclearLighting(text)) {
			// Keep the link only for successful conversational turns. A light
			// action ends its own link before making a single Yandex request.
			if l.api == nil {
				s.Audio = &duoStats{}
			}
			s.notify("WAIT_ANSWER")
			_, err := e.replyForQuestion(ctx, text)
			ok = err == nil
			if !ok {
				e.drop()
				if ctx.Err() != nil || !e.allowed() {
					break
				}
				reason := "NO_ANSWER"
				if errors.Is(err, errPlayback) {
					reason = "OUTPUT_FAILED"
				}
				s.miss(reason)
				s.IssueAudio = s.Audio
				if e.failure != "" {
					s.LastIssue = e.failure
				} else if errors.Is(err, errCloud) {
					s.LastIssue = "LINK_CLOSED"
				}
				s.save()
			}
			continue
		}
		e.drop()
		if len(roles) == 0 {
			s.miss("UNCLEAR")
			ok = false
			continue
		}
		if ctx.Err() != nil || !e.allowed() {
			break
		}
		s.notify("SENDING")
		rows := l.api.houseChange(ctx, roles, on)
		ok = s.record(rows)
	}
	return "STOPPED"
}

// Both the cue and normal answers yield to existing playback. No mixer,
// LEDs, system settings, or stock services are changed.
func houseOutputReady() bool {
	b, err := os.ReadFile("/proc/asound/card0/pcm0p/sub0/status")
	return err == nil && strings.TrimSpace(string(b)) == "closed" && unmuted()
}
func houseCue(ctx context.Context, d device, first, success bool) bool {
	if !houseOutputReady() {
		return false
	}
	c, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	p, err := d.openPlayer(c)
	if err != nil {
		return false
	}
	defer p.Abort()
	data := invitation(first)
	if !first && !success {
		data = append(append(data, make([]byte, 48*4*75)...), data...)
	}
	return p.Write(data) == nil && p.Drain() == nil
}

func houseAgent(parent context.Context, dir, run, release string, duo bool) int {
	s := &houseState{Run: run, Release: release, Rows: map[string]houseRow{}, dir: dir}
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	stop := func() bool { _, err := os.Lstat(filepath.Join(dir, "stop")); return !os.IsNotExist(err) }
	allowed := func() bool { return ctx.Err() == nil && unmuted() && !stop() }
	config := filepath.Join(dir, "client.json")
	cfg, err := loadCredentials(config)
	if os.Remove(config) != nil || err != nil || cfg.Talk || cfg.QuickLight || cfg.Probe != nil || cfg.Chandelier || cfg.FreshChandelier || (duo && cfg.Home != nil) || (!duo && !houseMap(cfg.Home)) {
		s.notify("BINDINGS")
		return 2
	}
	// Before any Yandex request require the same stock audio service.
	// The local subscription and the independent watchdog cover microphone use.
	var api *homeAPI
	if !duo {
		api = homeClient(cfg.Home, func() bool {
			if !allowed() {
				return false
			}
			checkCtx, done := context.WithTimeout(ctx, time.Second)
			defer done()
			return exec.CommandContext(checkCtx, "pidof", "maind").Run() == nil && allowed()
		})
		defer api.http.CloseIdleConnections()
		// Only the local Yandex client needs this private map.
		cfg.Home = nil
	}
	e := &engine{allowed: allowed, notice: s.notify, connect: func(c context.Context) (link, error) { return dial(c, cfg) }}
	d := device{dir: dir, notice: s.notify}
	e.speaker = func(c context.Context) (player, error) {
		if !allowed() || !houseOutputReady() {
			return nil, errPlayback
		}
		return d.openPlayer(c)
	}
	if duo {
		direct := e.speaker
		e.speaker = func(c context.Context) (player, error) { return &duoMeasured{newDuoOutput(c, direct), s.Audio}, nil }
	}
	go func() {
		tick := time.NewTicker(50 * time.Millisecond)
		defer tick.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-tick.C:
				if !allowed() {
					cancel()
					return
				}
			}
		}
	}()
	e.mic = func(c context.Context, _ bool) (capture, error) {
		in, err := openShared(c, allowed, s.notify)
		if err != nil {
			return nil, err
		}
		in.wakeOnly = true
		return in, nil
	}
	e.wake = func(c context.Context) error {
		model := newHouseKeyword()
		if model == nil {
			return errCapture
		}
		// An explicit local Enter on the owner's screen may substitute for
		// the name. Never monitor the physical key used by Alice.
		path := filepath.Join(dir, "wake")
		_ = os.Remove(path)
		return e.localOnlyAt(c, newReadySpotter(model), func() bool {
			if _, err := os.Stat(path); err == nil {
				return os.Remove(path) == nil
			}
			return false
		}, false, houseLimits)
	}
	played := false
	e.question = func(c context.Context, _ cueMode) (capture, error) {
		in, err := openShared(c, allowed, s.notify)
		if err != nil {
			return nil, err
		}
		in.bell = played
		s.notify("LISTENING")
		return in, nil
	}
	runLoop := houseLoop{state: s, e: e, api: api, bell: func(c context.Context, first, ok bool) bool {
		played = houseCue(c, d, first, ok)
		return played
	}}
	s.notify("LOCAL_START")
	end := runLoop.run(ctx)
	if !unmuted() {
		end = "MUTED"
	} else if stop() || parent.Err() != nil {
		end = "STOPPED"
	} else if end == "NO_INPUT" || end == "INPUT_LOST" {
		switch s.State {
		case "CHANNEL_FORMAT", "NO_CHANNEL", "NO_AUDIO":
			end = s.State
		}
	}
	s.notify(end)
	if end == "FINISH" || end == "STOPPED" || end == "MUTED" {
		return 0
	}
	return 6
}
