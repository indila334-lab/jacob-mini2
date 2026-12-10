package bridge

// Experimental opt-in, one explicitly addressed voice turn. No audio files,
// transcripts, session IDs or credentials are logged. Uses owner's own client.
import (
    "bytes"
    "context"
    "crypto/rand"
    "encoding/binary"
    "encoding/json"
    "errors"
    "net/http"
    "net/url"
    "os"
    "strings"
    "time"

    "github.com/coder/websocket"
    opus "github.com/skrashevich/go-opus"
    header "github.com/skrashevich/quasar-go-genproto/proto/alice/protos/api/alicekit/events/common/event_header"
    stream "github.com/skrashevich/quasar-go-genproto/proto/alice/protos/api/alicekit/events/stream_control"
    speak "github.com/skrashevich/quasar-go-genproto/proto/alice/protos/api/alicekit/events/tts_speak"
    server "github.com/skrashevich/quasar-go-genproto/proto/alice/protos/api/alicekit/protocol/server"
    "github.com/skrashevich/quasar-bridge/internal/reply"
    "github.com/skrashevich/quasar-bridge/internal/wire"
)

type leonXConfig struct {
    URL string `json:"url"`
    Token string `json:"token"`
    MAC string `json:"mac"`
    UUID string `json:"uuid"`
}
type leonXMessage struct {
    Type string `json:"type"`
    State string `json:"state,omitempty"`
    Text string `json:"text,omitempty"`
    Session string `json:"session_id,omitempty"`
    Rate int `json:"sample_rate,omitempty"`
    Audio struct { Rate int `json:"sample_rate"` } `json:"audio_params"`
}
type leonXResult struct {
    Text string
    Ogg []byte
}
func leonXEnabled() bool { return os.Getenv("LEON_XIAOZHI_CONFIG") != "" }
func leonXSelected(text string) bool {
    t := strings.TrimSpace(strings.ToLower(text))
    const prefix = "спроси нейросеть"
    if !strings.HasPrefix(t,prefix) { return false }
    rest := strings.TrimLeft(t[len(prefix):]," :,—-")
    return rest != "" && rest != t[len(prefix):]
}
func leonXLoad() (leonXConfig,error) {
    var c leonXConfig
    path:=os.Getenv("LEON_XIAOZHI_CONFIG")
    fi,err:=os.Stat(path)
    if err!=nil || !fi.Mode().IsRegular() || fi.Mode().Perm()&0077!=0 || fi.Size()>8192 { return c,errors.New("xiaozhi config unavailable") }
    b,err:=os.ReadFile(path)
    if err!=nil { return c,errors.New("xiaozhi config read") }
    if json.Unmarshal(b,&c)!=nil {return c,errors.New("xiaozhi config format")}
    u,err:=url.Parse(c.URL)
    if err!=nil || u.Scheme!="wss" || u.Hostname()=="" || u.User!=nil || c.Token=="" || c.MAC=="" || c.UUID=="" {return c,errors.New("xiaozhi config invalid")}
    return c,nil
}

// Re-encode the activated utterance into 60 ms mono Opus packets expected
// by the already proven XiaoZhi client. No synthetic speech or text ASR loop.
func leonXPackets(input []byte) ([][]byte,error) {
    pcm,err:=leonXDecodeInput(input)
    if err!=nil || len(pcm)==0 {return nil,errors.New("xiaozhi input decode")}
    enc,err:=opus.NewEncoder(opus.WithChannels(1),opus.WithBitrate(24000),opus.WithApplication(opus.ApplicationVoIP))
    if err!=nil {return nil,err}
    packets:=make([][]byte,0,(len(pcm)+959)/960)
    frame:=make([]int16,960)
    out:=make([]byte,1275)
    for off:=0;off<len(pcm);off+=960 {
        clear(frame)
        for i,v:=range pcm[off:min(off+960,len(pcm))] {
            v=max(-1,min(1,v))
            frame[i]=int16(v*32767)
        }
        n,err:=enc.EncodeSILK(frame,opus.BandwidthWideband,out)
        if err!=nil || n<1 || n>len(out) {return nil,errors.New("xiaozhi input encode")}
        packets=append(packets,bytes.Clone(out[:n]))
    }
    return packets,nil
}

// Pack one complete Opus packet per Ogg page; compute true duration by
// decoding each response packet, rather than assuming fixed output duration.
func leonXOggPage(packet []byte, serial, seq uint32, granule uint64, flags byte) []byte {
    n:=len(packet)/255+1
    page:=make([]byte,27+n+len(packet))
    copy(page,"OggS")
    page[5]=flags
    binary.LittleEndian.PutUint64(page[6:14],granule)
    binary.LittleEndian.PutUint32(page[14:18],serial)
    binary.LittleEndian.PutUint32(page[18:22],seq)
    page[26]=byte(n)
    for i:=0;i<n-1;i++ {page[27+i]=255}
    page[26+n]=byte(len(packet)%255)
    copy(page[27+n:],packet)
    binary.LittleEndian.PutUint32(page[22:26],oggChecksum(page))
    return page
}
func leonXOgg(rate int, packets [][]byte) ([]byte,error) {
    if rate!=8000 && rate!=12000 && rate!=16000 && rate!=24000 && rate!=48000 {return nil,errors.New("xiaozhi reply rate")}
    if len(packets)==0 || len(packets)>6000 {return nil,errors.New("xiaozhi reply count")}
    dec,err:=opus.NewDecoderWithOutput(rate,1)
    if err!=nil {return nil,err}
    var serialBytes [4]byte
    if _,err=rand.Read(serialBytes[:]);err!=nil {return nil,err}
    serial:=binary.LittleEndian.Uint32(serialBytes[:])
    head:=make([]byte,19)
    copy(head,"OpusHead"); head[8]=1;head[9]=1
    binary.LittleEndian.PutUint32(head[12:16],uint32(rate))
    tags:=[]byte("OpusTags\x00\x00\x00\x00\x00\x00\x00\x00")
    out:=append(leonXOggPage(head,serial,0,0,2),leonXOggPage(tags,serial,1,0,0)...)
    var granule uint64
    pcm:=make([]int16,rate*120/1000)
    for i,p:=range packets {
        if len(p)==0 || len(p)>1275 {return nil,errors.New("xiaozhi reply packet")}
        n,err:=dec.DecodeToInt16(p,pcm)
        if err!=nil || n<=0 {return nil,errors.New("xiaozhi reply decode")}
        granule+=uint64(n)*48000/uint64(rate)
        if granule>48000*300 || len(out)+len(p)>4*1024*1024 {return nil,errors.New("xiaozhi reply limit")}
        var flag byte
        if i==len(packets)-1 {flag=4}
        out=append(out,leonXOggPage(p,serial,uint32(i+2),granule,flag)...)
    }
    return out,nil
}
func leonXJSON(ctx context.Context,w *websocket.Conn,value any) error {
    b,err:=json.Marshal(value)
    if err!=nil{return err}
    return w.Write(ctx,websocket.MessageText,b)
}
// One authorized audio session can carry sequential conversation turns.
// The caller must serialize turns and close the session on exit.
// This client primitive does not change the live bridge routing policy.
type leonXSession struct {
    w *websocket.Conn
    id string
    rate int
    closed bool
}
func (s *leonXSession) Close(){
    if !s.closed {s.closed=true;s.w.CloseNow()}
}
func leonXOpenSession(ctx context.Context,c leonXConfig) (*leonXSession,error) {
    token:=c.Token
    if !strings.HasPrefix(token,"Bearer ") {token="Bearer "+token}
    h:=http.Header{"Authorization":{token},"Protocol-Version":{"1"},"Device-Id":{c.MAC},"Client-Id":{c.UUID}}
    w,_,err:=websocket.Dial(ctx,c.URL,&websocket.DialOptions{HTTPHeader:h})
    if err!=nil{return nil,errors.New("xiaozhi connect")}
    ready:=false
    defer func(){if !ready{w.CloseNow()}}()
    w.SetReadLimit(1024*1024)
    if err=leonXJSON(ctx,w,map[string]any{"type":"hello","version":1,"transport":"websocket","audio_params":map[string]any{"format":"opus","sample_rate":16000,"channels":1,"frame_duration":60}});err!=nil{return nil,err}
    k,b,err:=w.Read(ctx)
    var hello leonXMessage
    if err!=nil || k!=websocket.MessageText || json.Unmarshal(b,&hello)!=nil || hello.Type!="hello" || hello.Session=="" {return nil,errors.New("xiaozhi hello")}
    rate:=hello.Audio.Rate;if rate==0{rate=24000}
    ready=true
    return &leonXSession{w:w,id:hello.Session,rate:rate},nil
}
func leonXExchange(ctx context.Context,c leonXConfig,packets [][]byte) (leonXResult,error) {
    s,err:=leonXOpenSession(ctx,c)
    if err!=nil{return leonXResult{},err}
    defer s.Close()
    return s.Turn(ctx,packets)
}
func (s *leonXSession) Turn(ctx context.Context,packets [][]byte)(result leonXResult,err error){
    var empty leonXResult
    if s.closed || len(packets)==0 {return empty,errors.New("xiaozhi session unavailable")}
    completed:=false
    defer func(){if !completed{s.Close()}}()
    w:=s.w
    rate:=s.rate
    type received struct { result leonXResult; err error }
    done:=make(chan received,1)
    turnCtx,cancel:=context.WithCancel(ctx);defer cancel()
    go func(){
        var answer strings.Builder
        var frames [][]byte
        total:=0
        heard:=false
        for {
            kind,data,err:=w.Read(turnCtx)
            if err!=nil {done<-received{err:errors.New("xiaozhi read")};return}
            if kind==websocket.MessageBinary {
                total+=len(data)
                if len(data)==0 || len(data)>1275 || total>4*1024*1024 || len(frames)>=6000 {done<-received{err:errors.New("xiaozhi audio limit")};return}
                frames=append(frames,data);continue
            }
            var m leonXMessage
            if json.Unmarshal(data,&m)!=nil {done<-received{err:errors.New("xiaozhi event")};return}
            if m.Type=="alert" {done<-received{err:errors.New("xiaozhi alert")};return}
            if m.Type=="stt" && strings.TrimSpace(m.Text)!="" {heard=true}
            if m.Type!="tts" {continue}
            if m.State=="start" && m.Rate!=0 {rate=m.Rate}
            if m.State=="sentence_start" && answer.Len()+len(m.Text)<65536 {answer.WriteString(m.Text);answer.WriteByte(' ')}
            if m.State=="stop" {
                if !heard {done<-received{err:errors.New("xiaozhi no recognition")};return}
                ogg,err:=leonXOgg(rate,frames)
                done<-received{leonXResult{strings.TrimSpace(answer.String()),ogg},err};return
            }
        }
    }()
    send:=func(state string)error{return leonXJSON(turnCtx,w,map[string]any{"session_id":s.id,"type":"listen","state":state,"mode":"manual"})}
    if err=send("start");err!=nil{return empty,err}
    for _,packet:=range packets{
        select {case <-done:return empty,errors.New("xiaozhi response before input complete");default:}
        if err=w.Write(turnCtx,websocket.MessageBinary,packet);err!=nil{return empty,err}
        select {case <-done:return empty,errors.New("xiaozhi response before input complete");case <-turnCtx.Done():return empty,turnCtx.Err();case <-time.After(60*time.Millisecond):}
    }
    if err=send("stop");err!=nil{return empty,err}
    select {case r:=<-done: completed=r.err==nil;return r.result,r.err;case <-turnCtx.Done():return empty,turnCtx.Err()}
}
func leonXTurn(ctx context.Context,input []byte)(leonXResult,error){
    var empty leonXResult
    c,err:=leonXLoad();if err!=nil{return empty,err}
    packets,err:=leonXPackets(input);if err!=nil{return empty,err}
    return leonXExchange(ctx,c,packets)
}

// Deliver a native reply stream on the same requesting socket. Test fixture
// semantics match existing TtsSpeak + Ogg bytes + stream close. Physical
// Mini 2 acceptance of newly originated streams is a separate gate.
func (n *Native) leonXSpeak(p *nativeRequest,ogg []byte)error{
    var sid uint32
    for i:=0;i<8;i++{
        var b [4]byte
        if _,err:=rand.Read(b[:]);err!=nil{return err}
        id:=binary.BigEndian.Uint32(b[:])&0x3fffffff
        n.mu.Lock()
        free:=id!=0 && n.streams[id]==nil && n.blocked[id]==nil
        n.mu.Unlock()
        if free{sid=id;break}
    }
    if sid==0{return errors.New("xiaozhi stream id")}
    send:=func(m *server.TServerMessage)error{
        if err:=p.ctx.Err();err!=nil{return err}
        b,err:=(wire.Frame{Server:m,Prefix:[]byte("AAPI")}).Marshal()
        if err!=nil{return err}
        return n.down(p.ctx,websocket.MessageBinary,b)
    }
    start:=&server.TServerMessage{Message:&server.TServerMessage_Event{Event:&server.TServerMessage_TEvent{Header:&header.TEventHeader{MessageId:newID(),RefMessageId:p.id,StreamId:new(int64(sid))},Event:&server.TServerMessage_TEvent_TtsSpeak{TtsSpeak:&speak.TTtsSpeak{Format:"audio/opus"}}}}}
    if err:=send(start);err!=nil{return err}
    // One whole Ogg page per binary frame, preserving ordering and EOS.
    for len(ogg)>0{
        if err:=p.ctx.Err();err!=nil{return err}
        if len(ogg)<27{return errors.New("xiaozhi page")}
        nseg:=int(ogg[26]);size:=27+nseg
        if size>len(ogg){return errors.New("xiaozhi page")}
        for _,z:=range ogg[27:size]{size+=int(z)}
        if size>len(ogg){return errors.New("xiaozhi page")}
        b:=append(binary.BigEndian.AppendUint32(nil,sid),ogg[:size]...)
        if err:=n.down(p.ctx,websocket.MessageBinary,b);err!=nil{return err}
        ogg=ogg[size:]
    }
    closeStream:=&server.TServerMessage{Message:&server.TServerMessage_StreamControl{StreamControl:&stream.TStreamControl{MessageId:p.id,StreamId:int64(sid),Action:&stream.TStreamControl_Close{Close:&stream.TStreamControl_TActionClose{}}}}}
    if err:=send(closeStream);err!=nil{return err}
    reply.Delivered(p.ctx)
    return nil
}
