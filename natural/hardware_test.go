package main

import (
	"context"
	"encoding/binary"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestOnsetSpansLastPacket(t *testing.T) {
	r, w, e := os.Pipe()
	if e != nil {
		t.Fatal(e)
	}
	defer r.Close()
	defer w.Close()
	f := tone(5)
	raw := make([]byte, len(f)*2)
	for i, x := range f {
		binary.LittleEndian.PutUint16(raw[2*i:], uint16(x))
	}
	if _, err := w.Write(raw[:1024]); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { time.Sleep(110 * time.Millisecond); _, err := w.Write(raw[1024:]); done <- err }()
	ctx, cancel := context.WithTimeout(t.Context(), 60*time.Millisecond)
	defer cancel()
	got, err := (&mic{pcm: r, ready: true}).ReadFrame(ctx)
	if err != nil || got != f {
		t.Fatalf("lost speech onset %v", err)
	}
	if err = <-done; err != nil {
		t.Fatal(err)
	}
}
func TestPipesAndRelease(t *testing.T) {
	dir := t.TempDir()
	write := func(name, body string) {
		if e := os.WriteFile(filepath.Join(dir, name), []byte("#!/bin/sh\nset -eu\n"+body), 0700); e != nil {
			t.Fatal(e)
		}
	}
	d := device{dir: dir, notice: func(string) {}}
	for _, ok := range []bool{true, false} {
		ack := "JACOB_SOURCE_RELEASED_V1"
		if !ok {
			ack = "bad"
		}
		write("capture", `dd if=/dev/zero bs=1920 count=1 2>/dev/null
test "$(dd bs=1 count=1 2>/dev/null)" = S
echo `+ack+" >&3\n")
		c, err := d.openMic(t.Context(), true)
		if err != nil {
			t.Fatal(err)
		}
		if _, err = c.ReadFrame(t.Context()); err != nil {
			t.Fatal(err)
		}
		if (c.Release() == nil) != ok {
			t.Fatal("release mismatch")
		}
		frames := "100"
		if !ok {
			frames = "99"
		}
		write("pcm-output-armhf", "cat >/dev/null\necho PCM_PLAYBACK_DRAINED_FRAMES="+frames+"\n")
		p, err := d.openPlayer(t.Context())
		if err != nil {
			t.Fatal(err)
		}
		if err = p.Write(make([]byte, 400)); err != nil {
			t.Fatal(err)
		}
		if (p.Drain() == nil) != ok {
			t.Fatal("drain mismatch")
		}
		p.Abort()
	}
}
