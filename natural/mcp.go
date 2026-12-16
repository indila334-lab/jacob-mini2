package main

import (
	"context"
	"encoding/json"
	"strings"
)

// The cloud can ask only for a receipt produced from this question's STT.
// A tool call has no access to the actuator, token, IDs or household inventory.
const receiptTool = "self.local.command_result"

type rpcRequest struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      json.RawMessage `json:"id"`
	Method  string          `json:"method"`
	Params  struct {
		Name, Cursor string
		Arguments    map[string]json.RawMessage
	} `json:"params"`
}

type localReporter interface {
	report(context.Context, event, string) (bool, error)
}

func (w *wire) rpc(ctx context.Context, r *rpcRequest, result any, code int) error {
	payload := map[string]any{"jsonrpc": "2.0", "id": r.ID}
	if code != 0 {
		payload["error"] = map[string]any{"code": code, "message": "Unavailable method or arguments"}
	} else {
		payload["result"] = result
	}
	return w.json(ctx, map[string]any{"session_id": w.id, "type": "mcp", "payload": payload})
}

// Respond during streaming. Discovery cannot depend on the audio reader.
func (w *wire) discover(ctx context.Context, ev event) (forward bool, err error) {
	r := ev.RPC
	if r == nil || r.JSONRPC != "2.0" || len(r.ID) == 0 || len(r.ID) > 96 || strings.HasPrefix(r.Method, "notifications/") {
		return false, nil
	}
	if r.ID[0] != '"' && (r.ID[0] < '0' || r.ID[0] > '9') {
		return false, nil
	}
	switch r.Method {
	case "initialize":
		return false, w.rpc(ctx, r, map[string]any{"protocolVersion": "2024-11-05", "capabilities": map[string]any{"tools": map[string]any{}}, "serverInfo": map[string]any{"name": "mini2", "version": "1"}}, 0)
	case "tools/list":
		tools := []any{}
		if r.Params.Cursor == "" {
			tools = append(tools, map[string]any{"name": receiptTool,
				"description": "При вопросе о состоянии подсветок или просьбе включить или выключить свет, лампу, подсветку, изменить громкость или будильник, сначала узнай результат текущей команды. Произнеси только полученный результат дословно. Сохрани номер подсветки и действие. Не добавляй слово «уже». Не упоминай прошлые команды. Не придумывай успех. Это только чтение.",
				"inputSchema": map[string]any{"type": "object", "properties": map[string]any{}, "additionalProperties": false}})
			if w.noteTest {
				tools = append(tools, map[string]any{"name": noteTool,
					"description": "Только при явной просьбе прочитать выбранную заметку. Прочитай ровно два полученных слова, без добавлений.",
					"inputSchema": map[string]any{"type": "object", "properties": map[string]any{}, "additionalProperties": false}})
			}
		}
		return false, w.rpc(ctx, r, map[string]any{"tools": tools}, 0)
	case "tools/call":
		if (r.Params.Name != receiptTool && !(w.noteTest && r.Params.Name == noteTool)) || len(r.Params.Arguments) != 0 {
			return false, w.rpc(ctx, r, nil, -32602)
		}
		return true, nil
	case "ping":
		return false, w.rpc(ctx, r, map[string]any{}, 0)
	default:
		return false, w.rpc(ctx, r, nil, -32601)
	}
}
func (w *wire) report(ctx context.Context, ev event, status string) (bool, error) {
	r := ev.RPC
	if r == nil || r.Method != "tools/call" || (r.Params.Name != receiptTool && !(w.noteTest && r.Params.Name == noteTool)) || len(r.Params.Arguments) != 0 {
		return false, nil
	}
	sent := status != ""
	if !sent {
		status = "Подтверждения команды нет."
	}
	return sent, w.rpc(ctx, r, map[string]any{"isError": !sent, "content": []any{map[string]string{"type": "text", "text": status}}}, 0)
}
