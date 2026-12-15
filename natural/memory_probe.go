package main

import (
	"crypto/sha256"
	"encoding/hex"
	"strings"
	"unicode"
)

// Owner-operated tests are separate from everyday dialogue. The native test
// receives ONLY a salted digest. There is no plaintext answer to send again,
// no prompt injection, cached transcript or external memory in that mode.
type probeConfig struct {
	Mode, Salt, Digest, Note string
}

const (
	seedPhrase = "запомни талисман вымышленного маяка"
	askPhrase  = "какой талисман у вымышленного маяка"
	readPhrase = "прочитай выбранную заметку"
	noteTool   = "self.notes.read_selected"
)

func words(s string) string {
	s = strings.ReplaceAll(strings.ToLower(s), "ё", "е")
	return strings.Join(strings.FieldsFunc(s, func(x rune) bool { return !unicode.IsLetter(x) && !unicode.IsNumber(x) }), " ")
}

func (cfg probeConfig) matches(s string) bool {
	v := sha256.Sum256([]byte(cfg.Salt + " " + words(s)))
	return hex.EncodeToString(v[:]) == cfg.Digest
}

func (cfg probeConfig) valid() bool {
	salt, e := hex.DecodeString(cfg.Salt)
	digest, d := hex.DecodeString(cfg.Digest)
	if e != nil || d != nil || len(salt) != 16 || len(digest) != 32 {
		return false
	}
	switch cfg.Mode {
	case "native":
		return cfg.Note == ""
	case "bridge":
		return len(strings.Fields(cfg.Note)) == 2 && cfg.matches(cfg.Note)
	}
	return false
}

type memoryProbe struct {
	cfg          probeConfig
	first        [32]byte
	shared, done bool
}

func (p *memoryProbe) requested(question string) bool {
	return p != nil && p.cfg.Mode == "bridge" && !p.done && !p.shared &&
		strings.TrimSuffix(words(question), " назови только два слова") == readPhrase
}

func (p *memoryProbe) score(answer string) string {
	s := words(answer)
	if s == "" {
		return "NO_TEXT"
	}
	if p.cfg.matches(s) {
		return "MATCH"
	}
	items := strings.Fields(s)
	for n := 1; n < len(items); n++ {
		if p.cfg.matches(items[n-1] + " " + items[n]) {
			return "MENTION"
		}
	}
	return "NO_MATCH"
}

// Called after the real player receipt. A native recall is judged only when
// the previous socket is closed AND the server has supplied a different ID.
func (e *engine) checkMemory(question, answer string) {
	p := e.probe
	if p == nil || p.done {
		return
	}
	q := words(question)
	finish := func(result string) {
		prefix := "MEMORY_"
		if p.cfg.Mode == "bridge" {
			prefix = "NOTE_"
		}
		e.notice(prefix + result)
		p.done = true
	}
	if p.cfg.Mode == "bridge" {
		if strings.TrimSuffix(q, " назови только два слова") != readPhrase {
			finish("WRONG_QUESTION")
			return
		}
		if !p.shared {
			finish("NOT_REQUESTED")
			return
		}
		finish(p.score(answer))
		return
	}
	if e.peer == [32]byte{} {
		finish("NO_SESSION")
		return
	}
	if p.first == [32]byte{} {
		marker, ok := strings.CutPrefix(q, seedPhrase+" ")
		if !ok || !p.cfg.matches(marker) {
			finish("WRONG_SEED")
			return
		}
		previous, ok := e.session.(interface{ finishSession() bool })
		if !ok || !previous.finishSession() {
			finish("CLOSE_UNCONFIRMED")
			return
		}
		p.first = e.peer
		e.drop()
		e.notice("MEMORY_FIRST_CLOSED")
		return
	}
	if e.peer == p.first {
		finish("SAME_SESSION")
		return
	}
	if strings.TrimSuffix(q, " назови только два слова") != askPhrase {
		finish("WRONG_QUESTION")
		return
	}
	finish(p.score(answer))
}
