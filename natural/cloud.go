package main

import (
	"context"
	"encoding/binary"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/coder/websocket"
	opus "github.com/skrashevich/go-opus"
)

type credentials struct {
	Talk                  bool `json:"talk"`
	FreshChandelier       bool `json:"fresh_chandelier"`
	Chandelier            bool `json:"chandelier"`
	QuickLight            bool `json:"quick_light"`
	URL, Token, MAC, UUID string
	Home                  *homeConfig
	Probe                 *probeConfig
}

func loadCredentials(path string) (credentials, error) {
	var c credentials
	bad := errors.New("invalid credentials")
	f, e := os.Lstat(path)
	if e != nil || !f.Mode().IsRegular() || f.Mode().Perm() != 0600 || f.Size() > 8192 {
		return c, bad
	}
	data, e := os.ReadFile(path)
	if e != nil || json.Unmarshal(data, &c) != nil {
		return c, bad
	}
	u, e := url.Parse(c.URL)
	if (c.Probe != nil && (!c.Probe.valid() || c.Home != nil)) || (c.Home != nil && !c.Home.valid()) || e != nil || u.Scheme != "wss" || u.Hostname() == "" || u.User != nil || c.Token == "" || c.MAC == "" || c.UUID == "" {
		return c, bad
	}
	return c, nil
}

type event struct {
	Type, State, Text string
	Session           string      `json:"session_id"`
	RPC               *rpcRequest `json:"payload"`
	audio             []byte
}
type link interface {
	Start(context.Context) error
	Send(context.Context, *frame) error
	Stop(context.Context) error
	Events() <-chan event
	Close()
}

type wire struct {
	noteTest bool
	next     time.Time
	ws       *websocket.Conn
	id       string
	events   chan event
	cancel   context.CancelFunc
	once     sync.Once
	reason   atomic.Value
	encoder  *opus.Encoder
	packet   [1275]byte
}

func (w *wire) json(ctx context.Context, data any) error {
	raw, e := json.Marshal(data)
	if e != nil {
		return e
	}
	return w.write(ctx, websocket.MessageText, raw)
}
func (w *wire) write(ctx context.Context, k websocket.MessageType, b []byte) error {
	c, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	return w.ws.Write(c, k, b)
}

func dial(ctx context.Context, auth credentials) (link, error) {
	c, cancel := context.WithTimeout(ctx, 7*time.Second)
	defer cancel()
	token := auth.Token
	if !strings.HasPrefix(token, "Bearer ") {
		token = "Bearer " + token
	}
	header := http.Header{"Authorization": {token}, "Protocol-Version": {"1"}, "Device-Id": {auth.MAC}, "Client-Id": {auth.UUID}}
	// Do not forward credentials on a cross-origin redirect.
	client := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	ws, _, e := websocket.Dial(c, auth.URL, &websocket.DialOptions{HTTPHeader: header, HTTPClient: client})
	if e != nil {
		return nil, errors.New("connect")
	}
	ws.SetReadLimit(1024 * 1024)
	reader, stop := context.WithCancel(ctx)
	w := &wire{noteTest: auth.Probe != nil && auth.Probe.Mode == "bridge", ws: ws, events: make(chan event, 4), cancel: stop}
	ok := false
	defer func() {
		if !ok {
			w.Close()
		}
	}()
	e = w.json(c, map[string]any{"type": "hello", "version": 1, "transport": "websocket", "features": map[string]bool{"mcp": true},
		"audio_params": map[string]any{"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}})
	if e != nil {
		return nil, e
	}
	k, b, e := ws.Read(c)
	var hello event
	if e != nil || k != websocket.MessageText || json.Unmarshal(b, &hello) != nil || hello.Type != "hello" || hello.Session == "" {
		return nil, errors.New("hello")
	}
	w.id = hello.Session
	// Keep reading during the post-drain wait to service ping and notice goodbye.
	go w.pump(reader)
	ok = true
	return w, nil
}
func (w *wire) pump(ctx context.Context) {
	defer close(w.events)
	defer w.Close()
	for {
		k, b, e := w.ws.Read(ctx)
		if e != nil {
			if ctx.Err() == nil {
				reason := "SOCKET_CLOSED"
				var ce websocket.CloseError
				if errors.As(e, &ce) {
					ctrl, _ := json.Marshal(map[string]string{"code": ce.Reason})
					if endSignal("error", ctrl) == "CONTEXT_LIMIT_EXPLICIT" {
						reason = "CONTEXT_LIMIT_EXPLICIT"
					}
				}
				w.reason.Store(reason)
			}
			return
		}
		var ev event
		if k == websocket.MessageBinary {
			if len(b) == 0 || len(b) > 1275 {
				return
			}
			ev.audio = b
		} else {
			var header struct {
				Type    string
				Session string `json:"session_id"`
			}
			if json.Unmarshal(b, &header) != nil {
				return
			}
			if header.Type == "hello" || header.Session == "" || header.Session == w.id {
				if signal := endSignal(header.Type, b); signal != "" {
					w.reason.Store(signal)
					return
				}
			}
			if json.Unmarshal(b, &ev) != nil {
				// Unknown messages from newer services are unrelated to the acoustic turn.
				if header.Type == "stt" || header.Type == "tts" {
					return
				}
				continue
			}
		}
		if ev.Session != "" && ev.Session != w.id {
			continue
		}
		switch ev.Type {
		case "mcp":
			forward, e := w.discover(ctx, ev)
			if e != nil {
				return
			}
			if !forward {
				continue
			}
		case "goodbye", "alert", "error", "hello":
			return
		case "stt", "tts":
		default:
			if ev.audio == nil {
				continue
			}
		}
		select {
		case <-ctx.Done():
			return
		case w.events <- ev:
		}
	}
}
func (w *wire) Events() <-chan event { return w.events }
func (w *wire) Start(ctx context.Context) error {
	enc, e := opus.NewEncoder(opus.WithChannels(1), opus.WithBitrate(24000), opus.WithApplication(opus.ApplicationVoIP))
	if e != nil {
		return e
	}
	w.encoder = enc
	w.next = time.Now()
	return w.json(ctx, map[string]string{"session_id": w.id, "type": "listen", "state": "start", "mode": "manual"})
}
func (w *wire) Send(ctx context.Context, f *frame) error {
	// Pace backlog from TLS setup and the onset pre-roll against a
	// monotonic clock, without accumulating per-packet encoding latency.
	if delay := time.Until(w.next); delay > 0 {
		timer := time.NewTimer(delay)
		select {
		case <-timer.C:
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		}
	}
	w.next = w.next.Add(packetDuration)
	n, e := w.encoder.EncodeSILK(f[:], opus.BandwidthWideband, w.packet[:])
	if e != nil || n <= 0 || n > len(w.packet) {
		return errors.New("encode")
	}
	return w.write(ctx, websocket.MessageBinary, w.packet[:n])
}
func (w *wire) Stop(ctx context.Context) error {
	return w.json(ctx, map[string]string{"session_id": w.id, "type": "listen", "state": "stop"})
}
func (w *wire) Close() { w.once.Do(func() { w.cancel(); _ = w.ws.CloseNow() }) }

type audioDecoder struct {
	opus   *opus.Decoder
	mono   [5760]int16
	stereo [5760 * 4]byte
}

func (d *audioDecoder) Decode(b []byte) ([]byte, error) {
	if d.opus == nil {
		dec, e := opus.NewDecoderWithOutput(48000, 1)
		if e != nil {
			return nil, e
		}
		d.opus = &dec
	}
	n, e := d.opus.DecodeToInt16(b, d.mono[:])
	if e != nil || n < 1 || n > len(d.mono) {
		return nil, errors.New("decode")
	}
	for i, x := range d.mono[:n] {
		v := uint16(int32(x) / 4)
		binary.LittleEndian.PutUint16(d.stereo[i*4:], v)
		binary.LittleEndian.PutUint16(d.stereo[i*4+2:], v)
	}
	return d.stereo[:n*4], nil
}
