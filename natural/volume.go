package main

import (
	"context"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"
)

// Mini 2 softvol Master. Only fixed argv, no remote mixer names or scripts.
type mixer struct {
	mu  sync.Mutex
	run func(context.Context, ...string) ([]byte, error)
}

var percentage = regexp.MustCompile(`\[([0-9]{1,3})%\]`)

func runAmixer(ctx context.Context, args ...string) ([]byte, error) {
	path := "/usr/bin/amixer"
	if _, err := os.Stat(path); err != nil {
		path = "/bin/amixer"
	}
	cmd := exec.CommandContext(ctx, path, args...)
	cmd.Env = []string{"LC_ALL=C", "PATH=/usr/bin:/bin", "HOME=/root"}
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
	return cmd.Output()
}

func (m *mixer) read(ctx context.Context) int {
	output, err := m.run(ctx, "get", "Master")
	if err != nil {
		return -1
	}
	match := percentage.FindSubmatch(output)
	if len(match) != 2 {
		return -1
	}
	n, err := strconv.Atoi(string(match[1]))
	if err != nil || n > 100 {
		return -1
	}
	return n
}
func (m *mixer) change(ctx context.Context, delta, level int) (int, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	c, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	was := m.read(c)
	if was < 0 {
		return -1, false
	}
	if delta != 0 {
		level = min(100, max(0, was+delta))
	}
	if level < 0 || level > 100 {
		return -1, false
	}
	if level != was {
		if _, err := m.run(c, "set", "Master", strconv.Itoa(level)+"%"); err != nil {
			return -1, false
		}
	}
	actual := m.read(c)
	if actual < 0 || actual < level-1 || actual > level+1 {
		return -1, false
	}
	return actual, true
}

func volumeRequest(text string) (delta, level int, ok bool) {
	s := directRequest(text)
	switch s {
	case "громче", "сделай громче", "прибавь громкость":
		return 5, 0, true
	case "тише", "сделай тише", "убавь громкость":
		return -5, 0, true
	}
	s = strings.TrimPrefix(s, "поставь ")
	amount, has := strings.CutPrefix(s, "громкость ")
	if !has {
		return
	}
	amount = strings.TrimPrefix(amount, "на ")
	for i, name := range []string{"ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять"} {
		if amount == name || amount == strconv.Itoa(i) {
			return 0, i * 10, true
		}
	}
	for _, suffix := range []string{"%", " процентов", " процента", " процент"} {
		if n, found := strings.CutSuffix(amount, suffix); found {
			n = strings.TrimSpace(n)
			if v, err := strconv.Atoi(n); err == nil && v >= 0 && v <= 100 && strconv.Itoa(v) == n {
				return 0, v, true
			}
		}
	}
	return
}
func (m *mixer) control(ctx context.Context, text string, notice func(string)) string {
	delta, level, ok := volumeRequest(text)
	if !ok {
		return ""
	}
	v, success := m.change(ctx, delta, level)
	if !success {
		notice("VOLUME_UNKNOWN")
		return "Громкость не подтверждена."
	}
	notice("VOLUME_VERIFIED=" + strconv.Itoa(v))
	return "Громкость колонки " + strconv.Itoa(v) + "%."
}

// Independent, read-only evdev subscription for +/- throughout a trial. It
// never arms the microphone, even during cloud speech or after a lost link.
func (m *mixer) watchPad(ctx context.Context, notice func(string)) {
	pad := findButton()
	if pad == noButton {
		return
	}
	defer pad.close()
	ticker := time.NewTicker(60 * time.Millisecond)
	defer ticker.Stop()
	const size = strconv.IntSize/4 + 8
	var data [size * 12]byte
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			n, err := syscall.Read(int(pad), data[:])
			if err != nil || n <= 0 {
				continue
			}
			for _, key := range keyPresses(data[:n], size) {
				if key != 114 && key != 115 {
					continue
				}
				delta := 5
				if key == 114 {
					delta = -5
				}
				if v, ok := m.change(ctx, delta, 0); ok {
					notice("VOLUME_VERIFIED=" + strconv.Itoa(v))
				} else {
					notice("VOLUME_UNKNOWN")
				}
			}
		}
	}
}
