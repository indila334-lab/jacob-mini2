package main

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

const gpio = "/sys/class/gpio/gpio414/value"

func unmuted() bool {
	b, e := os.ReadFile(gpio)
	return e == nil && bytes.Equal(bytes.TrimSpace(b), []byte("1"))
}

type capture interface {
	pcmReader
	Release() error
}
type player interface {
	Write([]byte) error
	Drain() error
	Abort()
}

type device struct {
	dir    string
	notice func(string)
}

func (d device) child(ctx context.Context, name string, args ...string) *exec.Cmd {
	cmd := exec.CommandContext(ctx, filepath.Join(d.dir, name), args...)
	cmd.Dir = d.dir
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
	// Do not leak credentials to children.
	cmd.Env = []string{"PATH=/usr/bin:/bin:/usr/sbin:/sbin", "HOME=/root"}
	return cmd
}

type markerWriter struct {
	partial string
	notice  func(string)
}

func (w *markerWriter) Write(b []byte) (int, error) {
	lines := strings.Split(w.partial+string(b), "\n")
	w.partial = lines[len(lines)-1]
	if len(w.partial) > 128 {
		w.partial = ""
	}
	for _, line := range lines[:len(lines)-1] {
		switch line {
		case "PULSE", "READY", "CUE_NOTES", "CUE_LED", "CUE_TERMINAL", "RING_ON":
			w.notice(line)
		default:
			if value, ok := strings.CutPrefix(line, "FIRST_FRAME_MS="); ok && len(value) <= 9 {
				if _, err := strconv.ParseUint(value, 10, 32); err == nil {
					w.notice(line)
				}
			}
		}
	}
	return len(b), nil
}

type mic struct {
	cmd            *exec.Cmd
	pcm, stop, ack *os.File
	ready          bool
	notes          atomic.Bool
}

func (d device) openMic(ctx context.Context, follow bool) (capture, error) {
	arg := "--local"
	if follow {
		arg = "--follow"
	}
	return d.startMic(ctx, arg)
}

// A fresh, non-exclusive button descriptor per acquisition. A tap already
// used to wake the device cannot be reused to finish the first utterance.
type questionMic struct {
	*mic
	key actionButton
}

func (q *questionMic) cuePlayed() bool { return q.notes.Load() }

func (q *questionMic) ReadFrame(ctx context.Context) (frame, error) {
	f, err := q.mic.ReadFrame(ctx)
	if err == nil && q.key.pressed() {
		return frame{}, errCenter
	}
	return f, err
}

func (q *questionMic) Release() error {
	q.key.close()
	return q.mic.Release()
}

func (d device) openQuestion(ctx context.Context, cue cueMode) (capture, error) {
	src, err := d.startMic(ctx, string(cue))
	if err != nil {
		return nil, err
	}
	return &questionMic{mic: src, key: findButton()}, nil
}

func (d device) startMic(ctx context.Context, arg string) (*mic, error) {
	cmd := d.child(ctx, "capture", arg)
	in, out, e := os.Pipe()
	if e != nil {
		return nil, e
	}
	defer out.Close()
	control, stop, e := os.Pipe()
	if e != nil {
		in.Close()
		return nil, e
	}
	defer control.Close()
	ack, status, e := os.Pipe()
	if e != nil {
		in.Close()
		stop.Close()
		return nil, e
	}
	defer status.Close()
	cmd.Stdin = control
	cmd.Stdout = out
	cmd.ExtraFiles = []*os.File{status}
	m := &mic{cmd: cmd, pcm: in, stop: stop, ack: ack, ready: true}
	cmd.Stderr = &markerWriter{notice: func(line string) {
		if line == "CUE_NOTES" {
			m.notes.Store(true)
		}
		d.notice(line)
	}}
	if e = cmd.Start(); e != nil {
		in.Close()
		stop.Close()
		ack.Close()
		return nil, e
	}
	return m, nil
}

func (m *mic) ReadFrame(ctx context.Context) (frame, error) {
	var b [1920]byte
	end, deadline := ctx.Deadline()
	stall := time.Now().Add(4 * time.Second)
	if m.ready && (!deadline || stall.Before(end)) {
		end = stall
		deadline = false
	}
	if e := m.pcm.SetReadDeadline(end); e != nil {
		return frame{}, e
	}
	n, err := io.ReadFull(m.pcm, b[:])
	if err != nil {
		if deadline && errors.Is(err, os.ErrDeadlineExceeded) {
			// Do not lose an onset already in the pipe when a 60 ms
			// packet straddles the 30 second boundary. Inspect only real
			// samples, then finish the packet on the speech deadline.
			partial := decodeFrame(b[:])
			onset := false
			for i := 0; i < n/2; i += 320 {
				if speechShape(partial[i:min(i+320, n/2)]) {
					onset = true
					break
				}
			}
			if !onset {
				return frame{}, context.DeadlineExceeded
			}
			if e := m.pcm.SetReadDeadline(time.Now().Add(4 * time.Second)); e != nil {
				return frame{}, e
			}
			if _, e := io.ReadFull(m.pcm, b[n:]); e != nil {
				return frame{}, e
			}
			m.ready = true
			return decodeFrame(b[:]), nil
		}
		return frame{}, err
	}
	m.ready = true
	return decodeFrame(b[:]), nil
}

func (m *mic) Release() error {
	defer m.stop.Close()
	defer m.ack.Close()
	defer m.pcm.Close()
	// Never move on to ALSA output without both the exact receipt and child exit.
	timer := time.AfterFunc(4*time.Second, func() { _ = m.cmd.Process.Kill() })
	defer timer.Stop()
	_, e := m.stop.Write([]byte("S"))
	const receipt = "JACOB_SOURCE_RELEASED_V1\n"
	raw, err := io.ReadAll(io.LimitReader(m.ack, int64(len(receipt)+1)))
	if len(raw) > len(receipt) {
		_ = m.cmd.Process.Kill()
	}
	exit := m.cmd.Wait()
	if string(raw) != receipt {
		return errors.New("source receipt")
	}
	return errors.Join(e, err, exit)
}

type speaker struct {
	cmd     *exec.Cmd
	input   *os.File
	receipt *os.File
	size    int64
	waited  bool
}

func (d device) openPlayer(ctx context.Context) (player, error) {
	cmd := d.child(ctx, "pcm-output-armhf", "--play-stdin", "default")
	in, write, e := os.Pipe()
	if e != nil {
		return nil, e
	}
	defer in.Close()
	receipt, out, e := os.Pipe()
	if e != nil {
		write.Close()
		return nil, e
	}
	defer out.Close()
	cmd.Stdin = in
	cmd.Stdout = out
	if e = cmd.Start(); e != nil {
		write.Close()
		receipt.Close()
		return nil, e
	}
	return &speaker{cmd: cmd, input: write, receipt: receipt}, nil
}
func (p *speaker) Write(b []byte) error {
	if err := p.input.SetWriteDeadline(time.Now().Add(5 * time.Second)); err != nil {
		return err
	}
	n, e := p.input.Write(b)
	if e != nil {
		return e
	}
	if n != len(b) {
		return io.ErrShortWrite
	}
	p.size += int64(n)
	return nil
}
func (p *speaker) Drain() error {
	if e := p.input.Close(); e != nil {
		return e
	}
	timer := time.AfterFunc(12*time.Second, func() { _ = p.cmd.Process.Kill() })
	defer timer.Stop()
	e := p.cmd.Wait()
	p.waited = true
	if e != nil {
		return e
	}
	b, e := io.ReadAll(io.LimitReader(p.receipt, 128))
	if e != nil {
		return e
	}
	if p.size <= 0 || p.size%4 != 0 || strings.TrimSuffix(string(b), "\n") != fmt.Sprintf("PCM_PLAYBACK_DRAINED_FRAMES=%d", p.size/4) {
		return errors.New("playback drain receipt")
	}
	return nil
}
func (p *speaker) Abort() {
	_ = p.input.Close()
	_ = p.receipt.Close()
	if !p.waited {
		_ = p.cmd.Process.Kill()
		_ = p.cmd.Wait()
	}
}
