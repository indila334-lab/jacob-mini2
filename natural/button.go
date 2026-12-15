package main

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
)

// Mini 2 action pad only, read-only and non-exclusive. Do not monitor other
// input devices or convert volume/mute changes into permission to listen.
type actionButton int

const noButton actionButton = -1

func findButton() actionButton {
	entries, _ := filepath.Glob("/sys/class/input/event*/device/name")
	for _, file := range entries {
		data, err := os.ReadFile(file)
		if err != nil || strings.TrimSpace(string(data)) != "sar0_pad0" {
			continue
		}
		name := filepath.Base(filepath.Dir(filepath.Dir(file)))
		index, err := strconv.Atoi(strings.TrimPrefix(name, "event"))
		if err != nil || name != "event"+strconv.Itoa(index) || index < 0 {
			continue
		}
		fd, err := syscall.Open("/dev/input/"+name, syscall.O_CLOEXEC|syscall.O_RDONLY|syscall.O_NONBLOCK, 0)
		if err == nil {
			return actionButton(fd)
		}
	}
	return noButton
}

func (b actionButton) close() {
	if b != noButton {
		_ = syscall.Close(int(b))
	}
}

// The last eight bytes of struct input_event have the same layout on
// armhf (16 bytes) and amd64 (24 bytes).
func keyPresses(data []byte, size int) []uint16 {
	if (size != 16 && size != 24) || len(data)%size != 0 {
		return nil
	}
	var keys []uint16
	for n := size; n <= len(data); n += size {
		v := data[n-8 : n]
		if binary.LittleEndian.Uint16(v) == 1 && binary.LittleEndian.Uint32(v[4:]) == 1 {
			keys = append(keys, binary.LittleEndian.Uint16(v[2:]))
		}
	}
	return keys
}
func isTalk(data []byte, size int) bool {
	for _, key := range keyPresses(data, size) {
		if key == 582 {
			return true
		}
	}
	return false
}
func (b actionButton) pressed() bool {
	if b == noButton {
		return false
	}
	const size = strconv.IntSize/4 + 8
	var data [size * 12]byte
	n, err := syscall.Read(int(b), data[:])
	return err == nil && n > 0 && isTalk(data[:n], size)
}
