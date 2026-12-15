package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"
)

func TestRealWireCodecAndSession(t *testing.T) {
	results := make(chan error, 1)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		results <- serveTurns(r, w)
	}))
	defer server.Close()
	ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
	defer cancel()
	stream, err := dial(ctx, credentials{URL: "ws" + strings.TrimPrefix(server.URL, "http"), Token: "fixture", MAC: "device", UUID: "client"})
	if err != nil {
		t.Fatal(err)
	}
	defer stream.Close()
	for i := 0; i < 2; i++ {
		f := tone(5)
		if stream.Start(ctx) != nil || stream.Send(ctx, &f) != nil || stream.Stop(ctx) != nil {
			t.Fatal("send")
		}
		var d audioDecoder
		for _, typ := range []string{"stt", "tts", "", "tts"} {
			select {
			case ev, ok := <-stream.Events():
				if !ok || ev.Type != typ {
					t.Fatalf("bad event %q, want %q", ev.Type, typ)
				}
				if typ == "" {
					b, e := d.Decode(ev.audio)
					if e != nil || len(b) != 4*2880 {
						t.Fatalf("codec %d %v", len(b), e)
					}
				}
			case <-ctx.Done():
				t.Fatal("hung link")
			}
		}
	}
	if err = <-results; err != nil {
		t.Fatal(err)
	}
	select {
	case _, ok := <-stream.Events():
		if ok {
			t.Fatal("unobserved goodbye")
		}
	case <-ctx.Done():
		t.Fatal("did not close")
	}
}

func serveTurns(r *http.Request, w http.ResponseWriter) error {
	c, e := websocket.Accept(w, r, nil)
	if e != nil {
		return e
	}
	defer c.CloseNow()
	ctx := r.Context()
	read := func(kind, state string) error {
		k, b, err := c.Read(ctx)
		if err != nil {
			return err
		}
		var m struct {
			Type, State, Mode string
			Session           string `json:"session_id"`
		}
		if k != websocket.MessageText || json.Unmarshal(b, &m) != nil || m.Type != kind || m.State != state || state == "start" && m.Mode != "manual" || kind == "listen" && m.Session != "one" {
			return fmt.Errorf("bad %s %s", kind, state)
		}
		return nil
	}
	write := func(s string) error { return c.Write(ctx, websocket.MessageText, []byte(s)) }
	if e = read("hello", ""); e != nil {
		return e
	}
	if e = write(`{"type":"hello","session_id":"one"}`); e != nil {
		return e
	}
	for i := 0; i < 2; i++ {
		if e = read("listen", "start"); e != nil {
			return e
		}
		k, b, err := c.Read(ctx)
		if err != nil || k != websocket.MessageBinary || len(b) == 0 {
			return fmt.Errorf("missing Opus")
		}
		if e = read("listen", "stop"); e != nil {
			return e
		}
		if e = write(`{"type":"stt","text":"fixture"}`); e != nil {
			return e
		}
		if e = write(`{"type":"tts","state":"start"}`); e != nil {
			return e
		}
		if e = c.Write(ctx, websocket.MessageBinary, b); e != nil {
			return e
		}
		if e = write(`{"type":"tts","state":"stop"}`); e != nil {
			return e
		}
	}
	return write(`{"type":"goodbye"}`)
}
