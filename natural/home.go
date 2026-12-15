package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"
)

const (
	iotRoot = "https://api.iot.yandex.net/v1.0"
	onOff   = "devices.capabilities.on_off"
)

type lightRef struct{ ID, Type string }
type homeConfig struct {
	Token  string
	Lights map[string][]lightRef
	Words  map[string]string
}

// Bind only the explicitly selected devices. Group members are fixed at setup:
// a newly added appliance cannot become a voice-controlled target by accident.
func lightKind(kind string) bool {
	return kind == "devices.types.light" || strings.HasPrefix(kind, "devices.types.light.")
}

var rolePattern = regexp.MustCompile("^(lamp|backlight2?|extra[1-9][0-9]*)$")
var customWords = regexp.MustCompile("^[а-яёa-z0-9][а-яёa-z0-9 -]{0,62}$")

func (cfg *homeConfig) valid() bool {
	if cfg == nil || cfg.Token == "" || len(cfg.Lights) == 0 || len(cfg.Token) > 2048 || strings.ContainsAny(cfg.Token, " \r\n\t") {
		return false
	}
	seen := map[string]bool{}
	for target, role := range cfg.Words {
		if !customWords.MatchString(target) || len(cfg.Lights[role]) == 0 {
			return false
		}
		if names, _ := lightRequest("включи " + target); len(names) > 0 {
			return false
		}
	}
	for name, members := range cfg.Lights {
		if !rolePattern.MatchString(name) || len(members) == 0 {
			return false
		}
		for _, ref := range members {
			if !lightKind(ref.Type) && (len(members) > 1 || (ref.Type != "devices.types.switch" && ref.Type != "devices.types.socket")) {
				return false
			}
			if len(ref.ID) == 0 || len(ref.ID) > 128 || seen[ref.ID] {
				return false
			}
			for _, b := range ref.ID {
				if !(b == '-' || b == '_' || b >= '0' && b <= '9' || b >= 'a' && b <= 'z' || b >= 'A' && b <= 'Z') {
					return false
				}
			}
			seen[ref.ID] = true
		}
	}
	return true
}

type homeAPI struct {
	root    string
	http    *http.Client
	cfg     *homeConfig
	allowed func() bool
}

func homeClient(cfg *homeConfig, allowed func() bool) *homeAPI {
	if !cfg.valid() {
		return nil
	}
	return &homeAPI{iotRoot, &http.Client{
		Timeout:       5 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		Transport:     &http.Transport{MaxIdleConnsPerHost: 2, IdleConnTimeout: 30 * time.Second, TLSHandshakeTimeout: 4 * time.Second},
	}, cfg, allowed}
}

type actionState struct {
	Instance     string
	Value        *bool
	ActionResult struct{ Status string } `json:"action_result"`
}
type deviceReply struct {
	ID, Type, State string
	Capabilities    []struct {
		Type        string
		Retrievable bool
		State       json.RawMessage
	}
}
type homeReply struct {
	Status string
	deviceReply
	Devices []deviceReply
}

func (h *homeAPI) request(ctx context.Context, path string, body []byte) (homeReply, string) {
	var result homeReply
	method := http.MethodGet
	if body != nil {
		method = http.MethodPost
	}
	req, err := http.NewRequestWithContext(ctx, method, h.root+path, bytes.NewReader(body))
	if err != nil || !h.allowed() || ctx.Err() != nil {
		return result, "BLOCKED"
	}
	req.Header.Set("Authorization", "Bearer "+h.cfg.Token)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	res, err := h.http.Do(req)
	if err != nil {
		return result, "NETWORK"
	}
	defer res.Body.Close()
	if res.StatusCode == 401 || res.StatusCode == 403 {
		return result, "AUTH"
	}
	if res.StatusCode == 429 {
		return result, "RATE_LIMIT"
	}
	if res.StatusCode == http.StatusNotFound {
		return result, "NOT_FOUND"
	}
	if res.StatusCode >= 500 {
		return result, "UNAVAILABLE"
	}
	if res.StatusCode != http.StatusOK {
		return result, "API_ERROR"
	}
	b, err := io.ReadAll(io.LimitReader(res.Body, 256*1024+1))
	if err != nil || len(b) > 256*1024 || json.Unmarshal(b, &result) != nil {
		return result, "FORMAT"
	}
	if result.Status != "ok" {
		return result, "REJECTED"
	}
	return result, ""
}

func (h *homeAPI) state(ctx context.Context, ref lightRef) (bool, string) {
	result, fail := h.request(ctx, "/devices/"+ref.ID, nil)
	if fail != "" {
		return false, fail
	}
	if result.ID != ref.ID || result.Type != ref.Type {
		return false, "MISMATCH"
	}
	if result.State != "online" {
		return false, "OFFLINE"
	}
	var value *bool
	for _, c := range result.Capabilities {
		// GET describes all capabilities. Only the on/off state has a
		// boolean value. Brightness, temperature, HSV and modes are unrelated.
		if c.Type != onOff {
			continue
		}
		var state actionState
		if value != nil || !c.Retrievable || json.Unmarshal(c.State, &state) != nil ||
			state.Instance != "on" || state.Value == nil {
			return false, "UNKNOWN"
		}
		value = state.Value
	}
	if value == nil {
		return false, "UNKNOWN"
	}
	return *value, ""
}

func (h *homeAPI) change(ctx context.Context, refs []lightRef, on bool, changed map[string]bool) string {
	need := map[string]bool{}
	var batch []any
	for _, ref := range refs {
		value, fail := h.state(ctx, ref)
		if fail != "" {
			return fail
		}
		if value == on {
			continue
		}
		need[ref.ID] = true
		changed[ref.ID] = true
		batch = append(batch, map[string]any{"id": ref.ID, "actions": []any{map[string]any{
			"type": onOff, "state": map[string]any{"instance": "on", "value": on},
		}}})
	}
	if len(batch) == 0 {
		return "ALREADY"
	}
	data, _ := json.Marshal(map[string]any{"devices": batch})
	// Exactly one request. A lost response must never replay a write.
	reply, fail := h.request(ctx, "/devices/actions", data)
	if fail != "" {
		return "ACTION_" + fail
	}
	if len(reply.Devices) != len(batch) {
		return "PARTIAL"
	}
	for _, device := range reply.Devices {
		if !need[device.ID] || len(device.Capabilities) != 1 {
			return "PARTIAL"
		}
		c := device.Capabilities[0]
		var ack actionState
		if c.Type != onOff || json.Unmarshal(c.State, &ack) != nil ||
			ack.Instance != "on" || ack.ActionResult.Status != "DONE" {
			return "PARTIAL"
		}
		delete(need, device.ID)
	}
	// DONE alone is not a state observation. Poll reads only, also check
	// the members already in the desired state. Stay within the reply deadline.
	for _, ref := range refs {
		for {
			value, fail := h.state(ctx, ref)
			if fail != "" {
				return "CHECK_" + fail
			}
			if value == on {
				break
			}
			select {
			case <-ctx.Done():
				return "UNCONFIRMED"
			case <-time.After(750 * time.Millisecond):
			}
		}
	}
	return "VERIFIED"
}

// Only whole requests in the user's STT channel are eligible. No fuzzy match,
// negations, quoted instructions, cloud tool parameters or assistant speech.
func directRequest(s string) string {
	s = strings.ToLower(strings.TrimSpace(s))
	s = strings.TrimRight(s, ".!…")
	s = strings.Join(strings.Fields(s), " ")
	for _, lead := range []string{"джейкоб, ", "джейкоб ", "пожалуйста, ", "пожалуйста "} {
		s = strings.TrimPrefix(s, lead)
	}
	s = strings.TrimSuffix(strings.TrimSuffix(s, ", пожалуйста"), " пожалуйста")
	return s
}

func lightRequest(s string) (names []string, on bool) {
	verb, target, ok := strings.Cut(directRequest(s), " ")
	if !ok || (verb != "включи" && verb != "выключи") {
		return nil, false
	}
	switch target {
	case "лампу", "лампочку":
		names = []string{"lamp"}
	case "подсветку", "первую подсветку":
		names = []string{"backlight"}
	case "вторую подсветку":
		names = []string{"backlight2"}
	case "обе подсветки", "две подсветки":
		names = []string{"backlight", "backlight2"}
	case "лампу и подсветку", "лампочку и подсветку", "подсветку и лампу":
		names = []string{"lamp", "backlight"}
	}
	return names, verb == "включи"
}

func (h *homeAPI) control(ctx context.Context, text string, notice func(string)) string {
	names, on := lightRequest(text)
	if len(names) == 0 && h != nil {
		verb, target, _ := strings.Cut(directRequest(text), " ")
		if verb == "включи" || verb == "выключи" {
			on = verb == "включи"
			if name, ok := h.cfg.Words[target]; ok {
				names = []string{name}
			} else if target == "свет" {
				// "Light" can refer to several rooms. Never guess or claim
				// the credentials are missing without contacting the API.
				code := "LAMP_OFF_AMBIGUOUS"
				if on {
					code = "LAMP_ON_AMBIGUOUS"
				}
				notice(code)
				return "Уточни, какой свет. Назови лампу, группу или номер подсветки. Ничего не переключено."
			}
		}
	}
	if len(names) == 0 {
		return ""
	}
	cmd, state := "_OFF_", "выключено"
	if on {
		cmd, state = "_ON_", "включено"
	}
	_, target, _ := strings.Cut(directRequest(text), " ")
	if h != nil && len(h.cfg.Lights["backlight2"]) != 0 {
		switch target {
		case "подсветку", "лампу и подсветку", "лампочку и подсветку", "подсветку и лампу":
			notice("BACKLIGHT" + cmd + "AMBIGUOUS")
			return "Уточни, какую подсветку выбрать. Ничего не переключено."
		}
	}
	var result []string
	var refs []lightRef
	changed := map[string]bool{}
	failure := ""
	for _, name := range names {
		if h == nil || len(h.cfg.Lights[name]) == 0 {
			failure = "UNBOUND"
			break
		}
		refs = append(refs, h.cfg.Lights[name]...)
	}
	if failure == "" {
		c, cancel := context.WithTimeout(ctx, 12*time.Second)
		defer cancel()
		failure = h.change(c, refs, on, changed)
	}
	for _, name := range names {
		code := failure
		if code == "VERIFIED" {
			code = "ALREADY"
			for _, ref := range h.cfg.Lights[name] {
				if changed[ref.ID] {
					code = "VERIFIED"
					break
				}
			}
		}
		label := "Лампа"
		if strings.HasPrefix(name, "extra") {
			name = "other"
			label = "Выбранный свет"
		}
		notice(strings.ToUpper(name) + cmd + code)
		if name == "backlight" {
			label = "Подсветка"
			if h != nil && len(h.cfg.Lights["backlight2"]) != 0 {
				label = "Первая подсветка"
			}
		} else if name == "backlight2" {
			label = "Вторая подсветка"
		}
		outcome := "нет подтверждения. " + lightFailure(failure)
		if failure == "VERIFIED" || failure == "ALREADY" {
			if code == "ALREADY" {
				outcome = "уже " + state + "."
			} else {
				outcome = "Яндекс подтвердил состояние «" + state + "»."
			}
		}
		result = append(result, label+" — "+outcome)
	}
	return strings.Join(result, " ")
}

// Only fixed descriptions may leave the device via the receipt tool.
// In particular, never quote a provider's raw error or a configured alias.
func lightFailure(code string) string {
	switch strings.TrimPrefix(strings.TrimPrefix(code, "CHECK_"), "ACTION_") {
	case "OFFLINE":
		return "Устройство не в сети."
	case "AUTH":
		return "Яндекс отклонил доступ."
	case "RATE_LIMIT":
		return "Яндекс ограничил частоту запросов."
	case "FORMAT", "UNKNOWN":
		return "Не удалось прочитать состояние света."
	case "UNBOUND":
		return "Этот свет ещё не выбран."
	case "MISMATCH", "NOT_FOUND":
		return "Проверь выбранный свет в приложении."
	case "NETWORK", "UNAVAILABLE":
		return "Не удалось связаться с Яндексом."
	default:
		return "Проверь состояние в приложении."
	}
}
