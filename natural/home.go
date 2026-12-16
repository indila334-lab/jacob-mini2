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
	DirectLights bool `json:"direct_lights"`
	Token        string
	Lights       map[string][]lightRef
	Words        map[string]string
}

// Bind only the explicitly selected devices. Group members are fixed at setup:
// a newly added appliance cannot become a voice-controlled target by accident.
func lightKind(kind string) bool {
	return kind == "devices.types.light" || strings.HasPrefix(kind, "devices.types.light.")
}

var rolePattern = regexp.MustCompile("^(lamp|backlight2?|extra[1-9][0-9]*)$")
var numberedLamp = regexp.MustCompile(`^((первую|вторую|третью|четвёртую|четвертую|пятую) ламп(у|очку)|ламп(у|очку) (номер )?([0-9]+|один|два|три|четыре|пять))$`)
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
	observe func(string)
}

func homeClient(cfg *homeConfig, allowed func() bool) *homeAPI {
	if !cfg.valid() {
		return nil
	}
	return &homeAPI{iotRoot, &http.Client{
		Timeout:       5 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		Transport:     &http.Transport{MaxIdleConnsPerHost: 2, IdleConnTimeout: 30 * time.Second, TLSHandshakeTimeout: 4 * time.Second},
	}, cfg, allowed, nil}
}

type actionResult struct {
	Status    string
	ErrorCode string `json:"error_code"`
}

type actionState struct {
	Instance     string
	Value        *bool
	ActionResult actionResult `json:"action_result"`
}
type deviceReply struct {
	ID, Type, State string
	Groups          []string
	ActionResult    actionResult `json:"action_result"`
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

func (h *homeAPI) state(ctx context.Context, ref lightRef, groups *[]string) (bool, string) {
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
	if groups != nil {
		*groups = result.Groups
	}
	return *value, ""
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

// Only in the active light channel. Accommodate mistranscribed vocatives
// without scanning for a verb inside arbitrary reported or negated speech.
func lightUtterance(text string) string {
	s := directRequest(text)
	prefix, rest, ok := strings.Cut(s, " ")
	if !ok {
		return s
	}
	switch strings.TrimSuffix(prefix, ",") {
	case "жейков", "жейкоб", "джейков", "джекоб", "джеков", "джейк", "эй", "слушай", "дружище", "друг", "дорогой", "милый", "солнышко":
		return strings.TrimPrefix(strings.TrimPrefix(rest, "пожалуйста, "), "пожалуйста ")
	}
	return s
}

// Only two explicit infinitives in a direct request. Leave the local volume
// grammar unchanged. The target must still match an exact private binding.
func switchRequest(text string) string {
	s := lightUtterance(text)
	if target, ok := strings.CutPrefix(s, "я прошу "); ok {
		s = "можешь " + target
	}
	if !strings.HasPrefix(s, "можешь ") && !strings.HasPrefix(s, "можешь, ") {
		return s
	}
	s = strings.TrimSuffix(s, "?")
	s = strings.TrimPrefix(strings.TrimPrefix(s, "можешь, "), "можешь ")
	s = strings.TrimPrefix(s, "ты ")
	s = strings.TrimPrefix(strings.TrimPrefix(s, "пожалуйста, "), "пожалуйста ")
	s = strings.TrimSuffix(strings.TrimSuffix(s, ", пожалуйста"), " пожалуйста")
	switch verb, target, _ := strings.Cut(s, " "); verb {
	case "включить":
		return "включи " + target
	case "выключить":
		return "выключи " + target
	}
	return ""
}

func lightRequest(s string) (names []string, on bool) {
	verb, target, ok := strings.Cut(switchRequest(s), " ")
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

// Use the same ordinal as the phone's read-only map. Never put the spoken
// alias, room or a Yandex identifier in a diagnostic or an archived result.
func lightRole(name string) string {
	switch name {
	case "lamp", "backlight", "backlight2":
		return strings.ToUpper(name)
	}
	if n, ok := strings.CutPrefix(name, "extra"); ok && len(n) <= 4 && rolePattern.MatchString(name) {
		return "GROUP" + n
	}
	return "OTHER"
}

func lightSubject(names []string, on bool) string {
	role := lightRole(names[0])
	if len(names) == 2 {
		if names[0] == "backlight" {
			role = "STRIPS"
		} else {
			role = "LAMP_AND_BACKLIGHT"
		}
	}
	if on {
		return role + "_ON"
	}
	return role + "_OFF"
}

func (h *homeAPI) control(ctx context.Context, text string, notice func(string)) string {
	if h != nil {
		q := strings.TrimSuffix(lightUtterance(text), "?")
		switch q {
		case "а подсветку видишь первую, вторую", "видишь обе подсветки", "проверь обе подсветки", "проверь подсветки", "какие подсветки включены", "какие подсветки включены сейчас":
			return h.stripStatus(ctx, notice)
		}
	}
	names, on := lightRequest(text)
	if len(names) == 0 && h != nil {
		verb, target, _ := strings.Cut(switchRequest(text), " ")
		switch lightUtterance(text) {
		case "я прошу выключить", "я прошу включить", "включи", "выключи":
			notice("LIGHT_CLARIFY")
			return "Какой именно свет? Назови действие и свет вместе. Ничего не переключено."
		case "и первую подсветку", "и вторую подсветку", "первую подсветку", "вторую подсветку", "теперь вторую", "теперь вторую подсветку", "теперь займись второй", "теперь первую", "теперь первую подсветку", "теперь займись первой":
			notice("LIGHT_CLARIFY")
			return "Уточни, включить или выключить эту подсветку? Назови действие и подсветку вместе. Ничего не переключено."
		}
		if verb == "выключу" || verb == "включу" {
			// A statement about plans is not permission to change a device.
			_, bound := h.cfg.Words[target]
			if targets, _ := lightRequest("выключи " + target); bound || len(targets) > 0 {
				notice("LIGHT_CLARIFY")
				return "Уточни, это команда? Скажи «включи» или «выключи» и название света. Ничего не переключено."
			}
		}
		if verb == "включи" || verb == "выключи" {
			on = verb == "включи"
			if name, ok := h.cfg.Words[target]; ok {
				names = []string{name}
			} else if numberedLamp.MatchString(target) {
				code := "LAMP_OFF_UNBOUND"
				if on {
					code = "LAMP_ON_UNBOUND"
				}
				notice(code)
				return "Такой лампы в списке нет. Назови выбранную группу или подсветку. Ничего не переключено."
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
	_, target, _ := strings.Cut(switchRequest(text), " ")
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
	report := switchReport{subject: lightSubject(names, on)}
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
		failure = h.change(c, refs, on, changed, len(names) == 1, &report)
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
			label = "Группа света " + strings.TrimPrefix(name, "extra")
		}
		notice(lightRole(name) + cmd + code)
		if name == "backlight" {
			label = "Подсветка"
			if h != nil && len(h.cfg.Lights["backlight2"]) != 0 {
				label = "Первая подсветка"
			}
		} else if name == "backlight2" {
			label = "Вторая подсветка"
		}
		outcome := "нет подтверждения. " + lightFailure(failure)
		if len(names) == 1 && (failure == "PARTIAL" || failure == "UNCONFIRMED") {
			outcome = report.describe()
		}
		if failure == "ACKNOWLEDGED" {
			outcome = "Яндекс принял команду. Изменение света не подтверждено."
		}
		if failure == "VERIFIED" || failure == "ALREADY" {
			if code == "ALREADY" {
				outcome = "Яндекс показывает «" + state + "». Переход не подтверждён."
			} else {
				outcome = "Яндекс подтвердил состояние «" + state + "»."
				if name == "backlight" || name == "backlight2" {
					action := "Выключил "
					if on {
						action = "Включил "
					}
					target := "подсветку"
					if label == "Первая подсветка" {
						target = "первую подсветку"
					}
					if label == "Вторая подсветка" {
						target = "вторую подсветку"
					}
					result = append(result, action+target+".")
					continue
				}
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
	case "GROUP_CHANGED":
		return "Проверь состав группы. Команда не отправлена."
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

// Reject a spoken sentence that explicitly names the other strip when a
// single strip was selected. No text is persisted. Some providers omit
// sentence text entirely; the current receipt is still mandatory for audio.
var firstStrip = regexp.MustCompile(`(^|[^а-яё0-9])(перв(ая|ой|ую) подсветк[аиуе]|подсветк[аиуе] (номер )?(один|1))([^а-яё0-9]|$)`)
var secondStrip = regexp.MustCompile(`(^|[^а-яё0-9])(втор(ая|ой|ую) подсветк[аиуе]|подсветк[аиуе] (номер )?(два|2))([^а-яё0-9]|$)`)

var saysOff = regexp.MustCompile(`(^|[^а-яё])выключ(ен[ао]?|ил[аи]?)([^а-яё]|$)`)
var saysOn = regexp.MustCompile(`(^|[^а-яё])включ(ен[ао]?|ил[аи]?)([^а-яё]|$)`)

func conflictsWithStrip(receipt, sentence string) bool {
	if strings.Contains(receipt, ". Вторая подсветка — ") || strings.Contains(receipt, ". Включил вторую подсветку.") || strings.Contains(receipt, ". Выключил вторую подсветку.") {
		return false
	}
	first := strings.HasPrefix(receipt, "Первая подсветка — ") || strings.HasSuffix(receipt, " первую подсветку.")
	second := strings.HasPrefix(receipt, "Вторая подсветка — ") || strings.HasSuffix(receipt, " вторую подсветку.")
	if first == second {
		return false
	}
	line := strings.ReplaceAll(strings.ToLower(sentence), "ё", "е")
	if first && secondStrip.MatchString(line) || second && firstStrip.MatchString(line) {
		return true
	}
	return strings.HasPrefix(receipt, "Включил ") && saysOff.MatchString(line) ||
		strings.HasPrefix(receipt, "Выключил ") && saysOn.MatchString(line)
}

// Read only the two previously bound strips on explicit request. Do not
// infer reachability from a cached state or expose the household inventory.
func (h *homeAPI) stripStatus(ctx context.Context, notice func(string)) string {
	notice("LIGHT_READ_ONLY")
	c, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	var parts []string
	for i, role := range []string{"backlight", "backlight2"} {
		label := []string{"Первая подсветка", "Вторая подсветка"}[i]
		refs := h.cfg.Lights[role]
		if len(refs) != 1 {
			parts = append(parts, label+" не настроена.")
			continue
		}
		on, fail := h.state(c, refs[0], nil)
		if fail != "" {
			parts = append(parts, label+" — нет данных.")
			if fail == "AUTH" || fail == "BLOCKED" || fail == "RATE_LIMIT" {
				break
			}
		} else if on {
			parts = append(parts, label+" включена.")
		} else {
			parts = append(parts, label+" выключена.")
		}
	}
	return "По данным Яндекса. " + strings.Join(parts, " ")
}
