package main

import (
	"context"
	"errors"
	"math"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	opus "github.com/skrashevich/go-opus"
)

func tone(a int16) (f frame) {
	for i := range f {
		f[i] = int16(math.Round(float64(a) * math.Sin(float64(i)*2*math.Pi*203/16000)))
	}
	return
}

func TestWhisperAndLongQuestion(t *testing.T) {
	for _, level := range []int16{1, 5, 39, 99, 270, 12000} {
		f := tone(level)
		var silence frame
		var s segment
		for i := 0; i < 800; i++ {
			if s.feed(&f) || !s.active {
				t.Fatalf("cut speech at %d, gain %d", i, level)
			}
		}
		for i := 0; i < 19; i++ {
			if s.feed(&silence) {
				t.Fatal("cut short pause")
			}
		}
		if !s.feed(&silence) {
			t.Fatal("no endpoint")
		}
	}
	var s segment
	var dc frame
	for i := range dc {
		dc[i] = 1000
	}
	for i := 0; i < 500; i++ {
		if s.feed(&dc) || s.active {
			t.Fatal("DC opened a question")
		}
	}
	s.active = true
	for i := 0; i < 119; i++ {
		if s.feed(&dc) {
			t.Fatal("early fallback")
		}
	}
	if !s.feed(&dc) {
		t.Fatal("fallback missing")
	}
}

type simulatedMic struct {
	frames   int
	released *bool
	fail     bool
	gap      time.Duration
	idle     bool
}

func (m *simulatedMic) ReadFrame(c context.Context) (frame, error) {
	if m.gap > 0 || m.idle {
		if m.idle {
			<-c.Done()
			return frame{}, c.Err()
		}
		select {
		case <-time.After(m.gap):
			m.gap = 0
		case <-c.Done():
			return frame{}, c.Err()
		}
	}
	if m.frames > 0 {
		m.frames--
		return tone(1), nil
	}
	return frame{}, nil
}
func (m *simulatedMic) Release() error {
	if m.fail {
		return errors.New("no ACK")
	}
	*m.released = true
	return nil
}
func TestDrainAnchorsOnsetOnly(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		start := time.Now()
		time.Sleep(500 * time.Millisecond)
		m := &simulatedMic{gap: 29480 * time.Millisecond, frames: 2}
		_, seg, err := listen(t.Context(), m, start)
		if err != nil || !seg.active {
			t.Fatalf("lost late onset %v", err)
		}
		time.Sleep(20 * time.Second)
		if _, err = m.ReadFrame(t.Context()); err != nil {
			t.Fatal(err)
		}
		start = time.Now()
		time.Sleep(3 * time.Second)
		_, _, err = listen(t.Context(), &simulatedMic{idle: true}, start)
		if err != errIdle || time.Since(start) != 30*time.Second {
			t.Fatalf("bad idle %v after %v", err, time.Since(start))
		}
	})
}

type mockWire struct {
	events                    chan event
	stops, sent               int
	audio                     []byte
	command, disconnect, hang bool
}

func (w *mockWire) Start(context.Context) error              { return nil }
func (w *mockWire) Events() <-chan event                     { return w.events }
func (w *mockWire) Close()                                   {}
func (w *mockWire) Send(ctx context.Context, f *frame) error { w.sent++; return nil }
func (w *mockWire) Stop(context.Context) error {
	w.stops++
	if w.hang {
		return nil
	}
	if w.command {
		w.events <- event{Type: "stt", Text: "Джейкоб, закончили!"}
		return nil
	}
	w.events <- event{Type: "stt", Text: "synthetic question"}
	w.events <- event{Type: "tts", State: "start"}
	w.events <- event{Type: "tts", State: "sentence_start", Text: "synthetic answer"}
	w.events <- event{audio: w.audio}
	w.events <- event{Type: "tts", State: "stop"}
	if w.disconnect {
		close(w.events)
	}
	return nil
}

type sink struct{ fail bool }

func (*sink) Write(b []byte) error {
	if len(b) == 0 || len(b)%4 != 0 {
		return errors.New("bad output")
	}
	return nil
}
func (s *sink) Drain() error {
	if s.fail {
		return errors.New("no drain")
	}
	return nil
}
func (*sink) Abort() {}

type fakeMemory struct{ stored, recalls, restores int }

func (m *fakeMemory) Recall(context.Context, Identity, string) ([]Recollection, error) {
	m.recalls++
	return []Recollection{{Text: "fixture"}}, nil
}
func (m *fakeMemory) Restore(context.Context, Identity, []Recollection) error {
	m.restores++
	return nil
}
func (m *fakeMemory) Store(_ context.Context, id Identity, x Exchange) error {
	if id.Agent != "test" || x.Question == "" || x.Answer == "" {
		return errors.New("missing")
	}
	m.stored++
	return nil
}
func makePacket(t *testing.T) []byte {
	enc, err := opus.NewEncoder(opus.WithChannels(1), opus.WithBitrate(24000), opus.WithApplication(opus.ApplicationVoIP))
	if err != nil {
		t.Fatal(err)
	}
	b := make([]byte, 1275)
	f := tone(2500)
	n, err := enc.EncodeSILK(f[:], opus.BandwidthWideband, b)
	if err != nil {
		t.Fatal(err)
	}
	return b[:n]
}
func TestConversation(t *testing.T) {
	packet := makePacket(t)
	for _, tc := range []struct {
		name                                      string
		total                                     int
		closes, command, ackFail, drainFail, hang bool
		want                                      error
	}{
		{"past sixteen", 23, false, false, false, false, false, nil},
		{"provider rotates", 4, true, false, false, false, false, nil},
		{"command", 1, false, true, false, false, false, nil},
		{"lost ack", 1, false, false, true, false, false, errRelease},
		{"bad drain", 1, false, false, false, true, false, errPlayback},
		{"silent server", 1, false, false, false, false, true, errCloud},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				count, connections, played := 0, 0, 0
				released := false
				mem := &fakeMemory{}
				e := engine{
					allowed: func() bool { return true },
					memory:  MemoryHooks{Identity: Identity{Agent: "test"}, Backend: mem, Restorer: mem, SelectedCue: "fixture", Select: func(x Exchange) (Exchange, bool) { return x, true }},
					notice: func(s string) {
						if strings.Contains(s, "synthetic") {
							t.Fatal("speech logged")
						}
					},
					mic: func(ctx context.Context, follow bool) (capture, error) {
						if follow != (count > 0) {
							t.Fatal("wake state")
						}
						count++
						released = false
						return &simulatedMic{released: &released, idle: count > tc.total, frames: 4, fail: tc.ackFail}, nil
					},
					speaker: func(ctx context.Context) (player, error) {
						if !released {
							t.Fatal("speaker before ACK")
						}
						played++
						return &sink{fail: tc.drainFail}, nil
					},
					connect: func(ctx context.Context) (link, error) {
						connections++
						return &mockWire{events: make(chan event, 6), audio: packet, command: tc.command, hang: tc.hang, disconnect: tc.closes}, nil
					},
				}
				n, err := e.conversation(t.Context())
				if err != tc.want {
					t.Fatalf("got %v want %v", err, tc.want)
				}
				if tc.want != nil || tc.command {
					if n != 0 || mem.stored != 0 {
						t.Fatal("accepted failed or stop turn")
					}
					if !tc.drainFail && played != 0 {
						t.Fatal("unexpected playback")
					}
				} else if n != tc.total || played != n || mem.stored != n {
					t.Fatalf("truncated %d of %d", n, tc.total)
				}
				if tc.closes && connections != tc.total || !tc.closes && connections != 1 {
					t.Fatal("lost reuse/reconnection")
				}
				if connections != mem.restores || connections != mem.recalls {
					t.Fatal("restore not attached")
				}
			})
		})
	}
}
func TestCommandShape(t *testing.T) {
	for s, expected := range map[string]bool{"Джейкоб, закончили.": true, "ДЖЕЙКОБ закончили!": true, "Когда мы с Джейкобом закончили?": false, "Джейкоб, закончили ли мы?": false, "закончили": false} {
		if finishCommand(s) != expected {
			t.Fatal(s)
		}
	}
}
