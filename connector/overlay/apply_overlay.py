#!/usr/bin/env python3
"""Apply an isolated opt-in XiaoZhi prototype to the pinned upstream tree."""
from pathlib import Path
import shutil
import sys

root=Path(sys.argv[1])
bridge=root/"internal/bridge"
here=Path(__file__).resolve().parent
native=bridge/"native.go"
whisper=bridge/"whisper_audio.go"

def replace_once(text,old,new):
    if text.count(old)!=1:
        raise RuntimeError("upstream anchor not unique: "+old[:100])
    return text.replace(old,new,1)

s=native.read_text()
s=replace_once(s,"type Resolution struct {","type Resolution struct {\n\tleonXOgg []byte")
s=replace_once(s,'if p.started || p.canceled || (strings.TrimSpace(p.text) == "" && !p.final) {',
    'if p.started || p.canceled || (strings.TrimSpace(p.text) == "" && !p.final) || (leonXEnabled() && !p.isText && !p.final) {')
# Leave stock response resolver unchanged unless the owner explicitly asks for
# the neural-network route and the native client is configured.
s=replace_once(s,'\t\tif os.Getenv("QUASAR_AUTO_WHISPER") == "1" && strings.TrimSpace(text) != "" && len(audioInput) > 0 {',
    '\t\tuseXiaoZhi := leonXEnabled() && !p.isText && leonXSelected(text)\n\t\tif !useXiaoZhi && os.Getenv("QUASAR_AUTO_WHISPER") == "1" && strings.TrimSpace(text) != "" && len(audioInput) > 0 {')
s=replace_once(s,'\t\tif n.resolver != nil && strings.TrimSpace(text) != "" {',
    '''\t\tif useXiaoZhi {
            x, xerr := leonXTurn(p.ctx, audioInput)
            audioInput = nil
            if xerr == nil && len(x.Ogg) > 0 && x.Text != "" {
                result = Resolution{Route:"xiaozhi", Answer:x.Text, leonXOgg:x.Ogg}
                slog.Info("leon_xiaozhi_ready")
            } else {
                // Stock fallback before emitting any local audio.
                slog.Warn("leon_xiaozhi_unavailable")
            }
        } else if n.resolver != nil && strings.TrimSpace(text) != "" {''')
s=replace_once(s,'\treturn n.synthesize(p, speech)\n}', '''\tif len(result.leonXOgg) > 0 {
        return n.leonXSpeak(p,result.leonXOgg)
    }
    return n.synthesize(p, speech)
}''')
w=whisper.read_text()
w=replace_once(w,'if os.Getenv("QUASAR_AUTO_WHISPER") != "1" || len(data) < 4 {',
    'if (os.Getenv("QUASAR_AUTO_WHISPER") != "1" && !leonXEnabled()) || len(data) < 4 {')
a=w.index("func decodeWhisperOpus(")
b=w.index("\ntype whisperMetrics",a)
decoder=w[a:b].replace("func decodeWhisperOpus(","func leonXDecodeInput(",1)
decoder=replace_once(decoder,"if len(pcm)+count > 16000*10 {\n\t\t\t\t\treturn pcm, nil",
    'if len(pcm)+count > 16000*60 {\n\t\t\t\t\treturn nil, errors.New("xiaozhi input duration limit")')
# Upstream compressed input remains bounded at 192 KiB.
native.write_text(s)
whisper.write_text(w+"\n"+decoder)
for name in ("leon_xiaozhi.go","leon_xiaozhi_test.go"):
    shutil.copyfile(here/name,bridge/name)
print("LEON_XIAOZHI_OVERLAY_APPLIED")
