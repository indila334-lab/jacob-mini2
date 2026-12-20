package main

// Processed mono only. Wire reference: tangenx/station-wakeword,
// internal/quasar/ipc.go at fec55929f51be4d9317ae24a49a76f370bf43ace.
// No control messages to Alice. No raw channels, recordings or network listener.
import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"google.golang.org/protobuf/encoding/protowire"
	"io"
	"net"
	"os"
	"strconv"
	"time"
)

// Read one protobuf field at a time, keeping byte slices inside the current packet.
type field struct {
	tag  protowire.Number
	kind protowire.Type
	b    []byte
	n    uint64
}
type message []byte

func (m *message) take() (field, bool) {
	tag, kind, h := protowire.ConsumeTag(*m)
	if h < 0 {
		return field{}, false
	}
	src := (*m)[h:]
	f := field{tag: tag, kind: kind}
	var used int
	switch kind {
	case protowire.BytesType:
		f.b, used = protowire.ConsumeBytes(src)
	case protowire.VarintType:
		f.n, used = protowire.ConsumeVarint(src)
	case protowire.Fixed32Type, protowire.Fixed64Type:
		used = protowire.ConsumeFieldValue(tag, kind, src)
	default:
		return field{}, false
	}
	if used <= 0 {
		return field{}, false
	}
	*m = src[used:]
	return f, true
}

// Ignore other channels, never fall back to raw microphone samples.
func processed(ch message) ([]byte, string) {
	var name, data []byte
	valid := true
	for len(ch) > 0 {
		f, ok := ch.take()
		if !ok {
			return nil, "FORMAT"
		}
		switch f.tag {
		case 2:
			name = f.b
		case 3:
			data = f.b
		case 7:
			if f.kind != protowire.VarintType || f.n != 16000 {
				valid = false
			}
		case 8:
			if f.kind != protowire.VarintType || f.n != 1 {
				valid = false
			}
		}
	}
	if !bytes.Equal(name, []byte("vqe_0")) {
		return nil, ""
	}
	if !valid || len(data)%2 != 0 {
		return nil, "FORMAT"
	}
	return data, ""
}

func packet(m message, feed func([]byte) string) string {
	var member uint64
	var channels message
	for len(m) > 0 {
		f, ok := m.take()
		if !ok {
			return "FORMAT"
		}
		switch f.tag {
		case 252:
			channels = f.b
		case 253:
			member = f.n
		}
	}
	if member != 158 {
		return ""
	}
	for len(channels) > 0 {
		f, ok := channels.take()
		if !ok {
			return "FORMAT"
		}
		if f.tag != 1 || f.kind != protowire.BytesType {
			continue
		}
		b, err := processed(f.b)
		if err != "" {
			return err
		}
		if len(b) > 0 {
			if status := feed(b); status != "" {
				return status
			}
		}
	}
	return ""
}

func vqeRequest() []byte {
	// IOChannelRequest.request_vqe only. One fixed request, no audio output on the wire.
	request := protowire.AppendBytes(protowire.AppendTag(nil, 3, protowire.BytesType), nil)
	b := protowire.AppendTag(make([]byte, 4), 252, protowire.BytesType)
	b = protowire.AppendBytes(b, request)
	b = protowire.AppendVarint(protowire.AppendTag(b, 253, protowire.VarintType), 159)
	binary.LittleEndian.PutUint32(b, uint32(len(b)-4))
	return b
}

func sharedPort() int {
	// Only the configured local service, with the community client's default.
	var config struct {
		Audio struct {
			Port int `json:"port"`
		} `json:"yio_audio"`
	}
	f, err := os.Open("/system/vendor/quasar/quasar.cfg")
	if err == nil {
		defer f.Close()
		if json.NewDecoder(io.LimitReader(f, 1<<20)).Decode(&config) == nil && config.Audio.Port > 0 && config.Audio.Port <= 65535 {
			return config.Audio.Port
		}
	}
	return 9850
}

// Subscribe separately for name and question. Closing the name stream discards
// its unread samples. A response can never be the next question's pre-roll.
type sharedInput struct {
	conn     net.Conn
	stop     func() bool
	allowed  func() bool
	buf      []byte
	data     []byte
	notify   func(string)
	nextBeat time.Time
	bell     bool
	wakeOnly bool
}

func openShared(ctx context.Context, allowed func() bool, notify func(string)) (*sharedInput, error) {
	if !allowed() {
		return nil, errMuted
	}
	d := net.Dialer{Timeout: 2 * time.Second}
	conn, err := d.DialContext(ctx, "tcp4", "127.0.0.1:"+strconv.Itoa(sharedPort()))
	if err != nil {
		notify("NO_CHANNEL")
		return nil, err
	}
	return subscribeShared(ctx, conn, allowed, notify)
}

func subscribeShared(ctx context.Context, conn net.Conn, allowed func() bool, notify func(string)) (*sharedInput, error) {
	s := &sharedInput{conn: conn, allowed: allowed, notify: notify, buf: make([]byte, 1<<20)}
	s.stop = context.AfterFunc(ctx, func() { conn.Close() })
	b := vqeRequest()
	if !allowed() || ctx.Err() != nil || conn.SetWriteDeadline(time.Now().Add(2*time.Second)) != nil {
		s.Release()
		return nil, errCapture
	}
	if n, err := conn.Write(b); err != nil || n != len(b) {
		s.Release()
		return nil, errCapture
	}
	return s, nil
}

func (s *sharedInput) Release() error {
	s.stop()
	s.data = nil
	return s.conn.Close()
}
func (s *sharedInput) cuePlayed() bool { return s.bell }

// Community clients use a gain of 32 for this quiet channel. Limit gain
// to the actual frame's headroom. There is no minimum input level.
func boostVQE(f *frame) {
	peak := 1
	for _, v := range f {
		peak = max(peak, int(v), -int(v))
	}
	if peak >= 30000 {
		return
	}
	gain := min(32, 30000/peak)
	for i, v := range f {
		f[i] = int16(int(v) * gain)
	}
}
func (s *sharedInput) ReadFrame(ctx context.Context) (frame, error) {
	var f frame
	deadline := time.Now().Add(5 * time.Second)
	end, hasEnd := ctx.Deadline()
	if hasEnd && end.Before(deadline) {
		deadline = end
	}
	if s.conn.SetReadDeadline(deadline) != nil {
		return f, errCapture
	}
	pos := 0
	for pos < len(f) {
		if ctx.Err() != nil {
			return frame{}, ctx.Err()
		}
		if !s.allowed() {
			return frame{}, errMuted
		}
		if time.Now().After(deadline) {
			if hasEnd && !time.Now().Before(end) {
				return frame{}, context.DeadlineExceeded
			}
			return frame{}, errCapture
		}
		if len(s.data) == 0 {
			var hdr [4]byte
			_, err := io.ReadFull(s.conn, hdr[:])
			size := binary.LittleEndian.Uint32(hdr[:])
			if err == nil {
				if size == 0 || size > uint32(len(s.buf)) {
					s.notify("CHANNEL_FORMAT")
					return frame{}, errCapture
				}
				_, err = io.ReadFull(s.conn, s.buf[:size])
			}
			if err != nil {
				if hasEnd && !time.Now().Before(end) && errors.Is(err, os.ErrDeadlineExceeded) {
					return frame{}, context.DeadlineExceeded
				}
				s.notify("NO_AUDIO")
				return frame{}, errCapture
			}
			status := packet(s.buf[:size], func(b []byte) string {
				if s.data != nil && len(s.data) > 0 {
					return "FORMAT"
				}
				s.data = b
				return ""
			})
			if status != "" {
				s.notify("CHANNEL_FORMAT")
				return frame{}, errCapture
			}
			continue
		}
		n := min(len(f)-pos, len(s.data)/2)
		for i := 0; i < n; i++ {
			f[pos+i] = int16(binary.LittleEndian.Uint16(s.data[i*2:]))
		}
		s.data = s.data[2*n:]
		pos += n
	}
	if !s.allowed() {
		return frame{}, errMuted
	}
	// The local model already normalises a whole keyword window. A separate
	// gain every 60 ms distorts the level relationship between syllables.
	// Keep the command path exactly as in the first House release.
	if !s.wakeOnly {
		boostVQE(&f)
	}
	if time.Now().After(s.nextBeat) {
		s.notify("PULSE")
		s.nextBeat = time.Now().Add(3 * time.Second)
	}
	return f, nil
}
