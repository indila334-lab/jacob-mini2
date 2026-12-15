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

// Real local WebSocket. A tool cannot choose the target, run the command,
// access a second note or collect any private device identifiers.
func TestWireToolReceipts(t *testing.T) {
	audio := makePacket(t)
	for _, mode := range []string{"command", "no_tool", "note", "note_refused"} {
		t.Run(mode, func(t *testing.T) {
			bridge := strings.HasPrefix(mode, "note")
			result := make(chan error, 1)
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				result <- func() error {
					c, err := websocket.Accept(w, r, nil)
					if err != nil {
						return err
					}
					defer c.CloseNow()
					ctx := r.Context()
					read := func() (string, error) {
						k, data, err := c.Read(ctx)
						if err != nil || k != websocket.MessageText {
							return "", fmt.Errorf("read %v", err)
						}
						return string(data), nil
					}
					write := func(data any) error {
						b, _ := json.Marshal(data)
						return c.Write(ctx, websocket.MessageText, b)
					}
					hello, err := read()
					if err != nil || !strings.Contains(hello, `"mcp":true`) || strings.Contains(hello, "тестовый") || strings.Contains(hello, "private") {
						return fmt.Errorf("unsafe hello")
					}
					if err = write(map[string]any{"type": "hello", "session_id": "fixture"}); err != nil {
						return err
					}
					call := func(method, name string, extra bool) (string, error) {
						args := map[string]any{}
						if extra {
							args["device"] = "not-authorized"
						}
						if err := write(map[string]any{"type": "mcp", "session_id": "fixture", "payload": map[string]any{
							"jsonrpc": "2.0", "id": 9, "method": method, "params": map[string]any{"name": name, "arguments": args},
						}}); err != nil {
							return "", err
						}
						return read()
					}
					init, err := call("initialize", "", false)
					if err != nil || !strings.Contains(init, "2024-11-05") {
						return fmt.Errorf("initialize")
					}
					list, err := call("tools/list", "", false)
					if err != nil || !strings.Contains(list, receiptTool) || strings.Contains(list, noteTool) != bridge || strings.Contains(list, "тестовый предмет") {
						return fmt.Errorf("tools")
					}
					for _, args := range []struct {
						name  string
						extra bool
					}{{"self.home.switch", false}, {receiptTool, true}} {
						res, err := call("tools/call", args.name, args.extra)
						if err != nil || !strings.Contains(res, "-32602") {
							return fmt.Errorf("unsupported operation")
						}
					}
					question := "Включи лампу"
					if bridge {
						question = readPhrase
						if mode == "note_refused" {
							question = "Не " + readPhrase
						}
						early, err := call("tools/call", noteTool, false)
						if err != nil || strings.Contains(early, "тестовый предмет") || !strings.Contains(early, `"isError":true`) {
							return fmt.Errorf("early note leak")
						}
					}
					for i := 0; i < 2; i++ {
						if err = write(map[string]any{"type": "stt", "text": question}); err != nil {
							return err
						}
					}
					if mode != "no_tool" {
						tool := receiptTool
						if bridge {
							tool = noteTool
						}
						reply, err := call("tools/call", tool, false)
						if err != nil || strings.Contains(reply, "private") || strings.Contains(reply, "тестовый предмет") != (mode == "note") || strings.Contains(reply, "checked") != (mode == "command") {
							return fmt.Errorf("wrong receipt")
						}
						if bridge {
							reply, err = call("tools/call", tool, false)
							if err != nil || strings.Contains(reply, "тестовый предмет") {
								return fmt.Errorf("repeated note")
							}
						}
					}
					for _, state := range []string{"start", "sentence_start"} {
						if err = write(map[string]any{"type": "tts", "state": state, "text": "тестовый предмет"}); err != nil {
							return err
						}
					}
					if err = c.Write(ctx, websocket.MessageBinary, audio); err != nil {
						return err
					}
					return write(map[string]any{"type": "tts", "state": "stop"})
				}()
			}))
			defer server.Close()
			ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
			defer cancel()
			cred := credentials{URL: "ws" + strings.TrimPrefix(server.URL, "http"), MAC: "device", UUID: "client", Token: "fake"}
			var logs []string
			played, handled := 0, 0
			e := engine{
				allowed: func() bool { return true },
				notice:  func(s string) { logs = append(logs, s) },
				speaker: func(context.Context) (player, error) { played++; return &sink{}, nil },
			}
			if bridge {
				cfg := checkData("bridge")
				cred.Probe = &cfg
				e.probe = &memoryProbe{cfg: cfg}
			} else {
				e.local = func(c context.Context, text string) string { handled++; return "checked" }
			}
			stream, err := dial(ctx, cred)
			if err != nil {
				t.Fatal(err)
			}
			e.session = stream
			defer e.drop()
			_, err = e.reply(ctx)
			if serverErr := <-result; serverErr != nil {
				t.Fatal(serverErr)
			}
			if mode == "no_tool" {
				if err != errLocal || played != 0 || handled != 1 {
					t.Fatal(err, played, handled)
				}
			} else if err != nil || played != 1 || !bridge && handled != 1 {
				t.Fatal(err, played, handled)
			}
			statuses := strings.Join(logs, " ")
			if strings.Contains(statuses, "тестовый") || strings.Contains(statuses, "лампу") || strings.Contains(statuses, "NOTE_MATCH") != (mode == "note") {
				t.Fatal("wrong marker", statuses)
			}
		})
	}
}
