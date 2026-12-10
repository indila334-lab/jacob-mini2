package bridge

import (
    "bytes"
    "context"
    "encoding/binary"
    "encoding/json"
    "fmt"
    "net/http"
    "net/http/httptest"
    "strings"
    "testing"
    "time"
    "github.com/coder/websocket"
    opus "github.com/skrashevich/go-opus"
)

func leonXFixture(t *testing.T) [][]byte {
    t.Helper()
    enc,err:=opus.NewEncoder(opus.WithChannels(1),opus.WithBitrate(24000))
    if err!=nil{t.Fatal(err)}
    var frames [][]byte
    pcm:=make([]int16,960)
    buf:=make([]byte,1275)
    for i:=range pcm {pcm[i]=int16((i%40-20)*300)}
    for i:=0;i<5;i++{
        n,err:=enc.EncodeSILK(pcm,opus.BandwidthWideband,buf)
        if err!=nil{t.Fatal(err)}
        frames=append(frames,bytes.Clone(buf[:n]))
    }
    return frames
}
func TestLeonXiaoZhiSelection(t *testing.T){
    for _,v:=range []string{"спроси нейросеть почему снег белый","Спроси нейросеть: расскажи сказку"}{
        if !leonXSelected(v){t.Fatal(v)}
    }
    for _,v:=range []string{"включи свет","включи мою музыку","спроси нейросеть","спроси нейросетью",""}{
        if leonXSelected(v){t.Fatal(v)}
    }
}
func TestLeonXiaoZhiAudioRoundtrip(t *testing.T){
    frames:=leonXFixture(t)
    ogg,err:=leonXOgg(16000,frames)
    if err!=nil{t.Fatal(err)}
    var last uint64
    var eos bool
    for len(ogg)>0{
        size:=27+int(ogg[26])
        for _,n:=range ogg[27:size]{size+=int(n)}
        page:=ogg[:size]
        if oggChecksum(page)!=binary.LittleEndian.Uint32(page[22:26]){t.Fatal("CRC")}
        last=binary.LittleEndian.Uint64(page[6:14])
        eos=page[5]&4!=0
        ogg=ogg[size:]
    }
    if last!=5*2880 || !eos {t.Fatal("duration or EOS",last,eos)}
    ogg,err=leonXOgg(16000,frames)
    if err!=nil{t.Fatal(err)}
    packets,err:=leonXPackets(ogg)
    if err!=nil || len(packets)!=5 {t.Fatal("input re-encode",len(packets),err)}
}
func TestLeonXiaoZhiMockConversation(t *testing.T){
    frames:=leonXFixture(t)
    errs:=make(chan error,1)
    srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
        w,err:=websocket.Accept(rw,r,nil)
        if err!=nil{errs<-err;return}
        defer w.CloseNow()
        ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
        _,b,err:=w.Read(ctx)
        if err!=nil{errs<-err;return}
        var m leonXMessage
        if err=json.Unmarshal(b,&m);err!=nil{errs<-err;return}
        err=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}})
        if err!=nil{errs<-err;return}
        for{
            k,b,err:=w.Read(ctx)
            if err!=nil{errs<-err;return}
            if k==websocket.MessageText && strings.Contains(string(b),"\"state\":\"stop\""){break}
        }
        for _,m:=range []map[string]any{{"type":"stt","text":"test"},{"type":"tts","state":"start"},{"type":"tts","state":"sentence_start","text":"Ответ"}}{
            if err=leonXJSON(ctx,w,m);err!=nil{errs<-err;return}
        }
        for _,p:=range frames{if err=w.Write(ctx,websocket.MessageBinary,p);err!=nil{errs<-err;return}}
        errs<-leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
    }))
    defer srv.Close()
    ctx,cancel:=context.WithTimeout(t.Context(),8*time.Second);defer cancel()
    result,err:=leonXExchange(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"},frames)
    if err!=nil{t.Fatal(err)}
    if result.Text!="Ответ" || !bytes.HasPrefix(result.Ogg,[]byte("OggS")){t.Fatal("invalid reply")}
    if err=<-errs;err!=nil{t.Fatal(err)}
}

func TestLeonXiaoZhiTwoTurnsOneSession(t *testing.T){
    frames:=leonXFixture(t)
    serverDone:=make(chan error,1)
    srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
        serverDone<-func()error{
            w,err:=websocket.Accept(rw,r,nil)
            if err!=nil{return err}
            defer w.CloseNow()
            ctx,cancel:=context.WithTimeout(r.Context(),8*time.Second);defer cancel()
            _,b,err:=w.Read(ctx)
            if err!=nil{return err}
            var hello leonXMessage
            if err=json.Unmarshal(b,&hello);err!=nil{return err}
            if hello.Type!="hello"{return fmt.Errorf("missing hello")}
            if err=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"same-session","audio_params":map[string]any{"sample_rate":16000}});err!=nil{return err}
            for _,answer:=range []string{"Первый ответ","Второй ответ"}{
                _,b,err=w.Read(ctx)
                if err!=nil{return err}
                var start leonXMessage
                if err=json.Unmarshal(b,&start);err!=nil{return err}
                if start.Type!="listen"||start.State!="start"||start.Session!="same-session"{return fmt.Errorf("wrong session start")}
                count:=0
                for {
                    k,b,err:=w.Read(ctx)
                    if err!=nil{return err}
                    if k==websocket.MessageBinary{count++;continue}
                    var stop leonXMessage
                    if err=json.Unmarshal(b,&stop);err!=nil{return err}
                    if stop.Type!="listen"||stop.State!="stop"||stop.Session!="same-session"{return fmt.Errorf("wrong session stop")}
                    break
                }
                if count!=len(frames){return fmt.Errorf("wrong audio count")}
                for _,m:=range []map[string]any{{"type":"stt","text":"fixture"},{"type":"tts","state":"start"},{"type":"tts","state":"sentence_start","text":answer}}{
                    if err=leonXJSON(ctx,w,m);err!=nil{return err}
                }
                for _,p:=range frames{if err=w.Write(ctx,websocket.MessageBinary,p);err!=nil{return err}}
                if err=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"});err!=nil{return err}
            }
            return nil
        }()
    }))
    defer srv.Close()
    ctx,cancel:=context.WithTimeout(t.Context(),10*time.Second);defer cancel()
    s,err:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
    if err!=nil{t.Fatal(err)}
    defer s.Close()
    for _,want:=range []string{"Первый ответ","Второй ответ"}{
        r,err:=s.Turn(ctx,frames)
        if err!=nil||r.Text!=want||!bytes.HasPrefix(r.Ogg,[]byte("OggS")){t.Fatalf("turn=%q err=%v",r.Text,err)}
    }
    if err=<-serverDone;err!=nil{t.Fatal(err)}
}
