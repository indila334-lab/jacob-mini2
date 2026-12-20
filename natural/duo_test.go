package main

import (
	"bytes"
	"context"
	"errors"
	"testing"
	"testing/synctest"
	"time"
)

type duoSink struct {
	buf *bytes.Buffer
	n   int
	end func(int)
}

func (s *duoSink) Write(b []byte) error {
	s.n += len(b)
	_, err := s.buf.Write(b)
	return err
}
func (s *duoSink) Drain() error { s.end(s.n); return nil }
func (s *duoSink) Abort()       {}

func TestDuoGapAndLongStream(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var got, want bytes.Buffer
		var segments []int
		p := newDuoOutput(t.Context(), func(ctx context.Context) (player, error) {
			return &duoSink{buf: &got, end: func(n int) { segments = append(segments, n) }}, nil
		})
		defer p.Abort()
		b := make([]byte, pcmSecond*60/1000)
		for i := 0; i < 1100; i++ {
			b[0] = byte(i)
			want.Write(b)
			if err := p.Write(b); err != nil {
				t.Fatal(err)
			}
			if i == 4 {
				time.Sleep(2 * time.Second)
				synctest.Wait()
				if !bytes.Equal(got.Bytes(), want.Bytes()) || len(segments) != 1 {
					t.Fatal("gap not drained", segments)
				}
			}
		}
		if err := p.Drain(); err != nil || !bytes.Equal(got.Bytes(), want.Bytes()) || len(segments) < 3 {
			t.Fatal("missing or duplicate samples", err, segments)
		}
		for _, n := range segments {
			if n <= 0 || n >= 60*pcmSecond {
				t.Fatal(n)
			}
		}
	})
}

func TestDuoPlaybackError(t *testing.T) {
	p := newDuoOutput(t.Context(), func(context.Context) (player, error) { return nil, errPlayback })
	if err := p.Write(make([]byte, 100)); err != nil {
		t.Fatal(err)
	}
	if !errors.Is(p.Drain(), errPlayback) || p.stage != "OPEN" {
		t.Fatal(p.stage)
	}
	p.Abort()
}

func TestDuoDialogue(t *testing.T) {
	s := &houseState{Rows: map[string]houseRow{}}
	phrases := []string{"Почему темно?", "А на закате?", "Алиса, включи свет", "Заверши разговор", "И снова привет", "Закончили"}
	at, opens, wakes := 0, 0, 0
	released := true
	e := &engine{allowed: func() bool { return true }, notice: s.notify,
		wake: func(context.Context) error {
			wakes++
			if at == len(phrases) {
				return errCapture
			}
			return nil
		},
		question: func(context.Context, cueMode) (capture, error) {
			if !released || at >= len(phrases) {
				t.Fatal("extra capture")
			}
			released = false
			return &taggedMic{&simulatedMic{frames: 3, released: &released}, 2000}, nil
		},
		connect: func(context.Context) (link, error) {
			return &scriptedHouseLink{mockWire: &mockWire{events: make(chan event, 8), audio: makePacket(t)}, next: func() string { v := phrases[at]; at++; return v }}, nil
		},
		speaker: func(c context.Context) (player, error) {
			opens++
			fail := opens == 1
			return &duoMeasured{newDuoOutput(c, func(context.Context) (player, error) { return &sink{fail: fail}, nil }), s.Audio}, nil
		}}
	l := houseLoop{s, e, nil, func(context.Context, bool, bool) bool { return true }}
	if end := l.run(t.Context()); end != "NO_INPUT" || wakes != 4 || s.Answers != 2 || opens != 3 || s.Turns != 0 || s.LastIssue != "PCM_DRAIN" || s.Missed != 1 || s.IssueAudio == nil || s.IssueAudio.DecodedMS == 0 || s.IssueAudio.DrainedMS != 0 || s.Audio.DrainedMS == 0 {
		t.Fatal(end, wakes, s, opens)
	}
}
