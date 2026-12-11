package main
import(
 "bytes"
 "context"
 "encoding/json"
 "encoding/binary"
 opus "github.com/skrashevich/go-opus"
 "fmt"
 "io"
 "os"
 "errors"
 "sync"
 "net/http"
 "net/http/httptest"
 "strings"
 "testing"
 "syscall"
 "time"
 "github.com/coder/websocket"
)
func TestNativeAutoStreaming(t *testing.T){
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
   _,_,e=w.Read(ctx);if e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   _,b,e:=w.Read(ctx);if e!=nil{return e}
   var msg map[string]any
   if json.Unmarshal(b,&msg)!=nil||msg["mode"]!="auto"||msg["state"]!="start"{return fmt.Errorf("not auto")}
   k,b,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary||len(b)==0{return fmt.Errorf("no input")}
   for _,m:=range []map[string]any{{"type":"stt","text":"fixture"},{"type":"tts","state":"start"}}{
    if e=leonXJSON(ctx,w,m);e!=nil{return e}
   }
   if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"sentence_start","text":"Fixture?"});e!=nil{return e}
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
 s,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer s.Close()
 var out bytes.Buffer
 var marks []string
 e=autoTurn(ctx,s,bytes.NewReader(make([]byte,1920*100)),&out,func()bool{return true},func(m string){marks=append(marks,m)})
 if !strings.Contains(strings.Join(marks,"\n"),"REPLY_TEXT=matches_stt"){t.Fatal("missing echo classification",marks)}
 if e!=nil{t.Fatal(e)}
 if out.Len()!=5*2880*4{t.Fatal("wrong PCM duration",out.Len())}
 if e=<-done;e!=nil{t.Fatal(e)}
}

// Offline synthetic long-answer regression, no real-time playback or external service.
func TestAutoReplyBeyondFormerThirtySecondLimit(t *testing.T){
 frames:=leonXFixture(t)
 const repetitions=104 // 31.2 seconds decoded from synthetic 60 ms packets
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),20*time.Second);defer cancel()
   _,_,e=w.Read(ctx);if e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   _,b,e:=w.Read(ctx);if e!=nil{return e}
   var msg map[string]any
   if json.Unmarshal(b,&msg)!=nil||msg["mode"]!="auto"||msg["state"]!="start"{return fmt.Errorf("not auto")}
   k,b,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary||len(b)==0{return fmt.Errorf("no input")}
   for _,m:=range []map[string]any{{"type":"stt","text":"fixture"},{"type":"tts","state":"start"}}{
    if e=leonXJSON(ctx,w,m);e!=nil{return e}
   }
   for i:=0;i<repetitions;i++{for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),25*time.Second);defer cancel()
 s,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer s.Close()
 var marks []string
 written:=0
 e=autoTurnWithIO(ctx,s,func(_ context.Context,b []byte)(int,error){clear(b);return len(b),nil},func(_ context.Context,b []byte)(int,error){written+=len(b);return len(b),nil},func()bool{return true},func(m string){marks=append(marks,m)})
 if e!=nil{t.Fatal(e)}
 if written!=repetitions*5*2880*4{t.Fatal("wrong PCM duration",written)}
 if !strings.Contains(strings.Join(marks,"\n"),"REPLY_PCM_MS=31200"){t.Fatal("missing duration",marks)}
 if e=<-done;e!=nil{t.Fatal(e)}
}

 // Host-only regression: the simulated server refuses to finish TTS until
 // a simulated speaker has received PCM. No real device, microphone or cloud.
type firstPCMWriter struct {
    out bytes.Buffer
    first chan struct{}
    once sync.Once
}
func (w *firstPCMWriter) Write(p []byte)(int,error){
    n,e:=w.out.Write(p)
    if n>0{w.once.Do(func(){close(w.first)})}
    return n,e
}
func TestAutoFirstPCMBeforeTTSStop(t *testing.T){
    frames:=leonXFixture(t)
    sink:=&firstPCMWriter{first:make(chan struct{})}
    done:=make(chan error,1)
    srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
        done<-func()error{
            w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
            ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
            if _,_,e=w.Read(ctx);e!=nil{return e}
            if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
            k,b,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageText{return fmt.Errorf("no listen")}
            var msg map[string]any
            if json.Unmarshal(b,&msg)!=nil||msg["state"]!="start"||msg["mode"]!="auto"{return fmt.Errorf("wrong listen mode")}
            k,_,e=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("no audio")}
            if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
            if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
            if e=w.Write(ctx,websocket.MessageBinary,frames[0]);e!=nil{return e}
            select{case <-sink.first:case <-ctx.Done():return fmt.Errorf("PCM buffered until stop")}
            for _,p:=range frames[1:]{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
            return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
        }()
    }))
    defer srv.Close()
    ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
    s,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
    if e!=nil{t.Fatal(e)};defer s.Close()
    r,w:=io.Pipe();defer r.Close();defer w.Close()
    inputDone:=make(chan struct{})
    go func(){defer close(inputDone);_,_=w.Write(make([]byte,1920))}()
    e=autoTurn(ctx,s,r,sink,func()bool{return true},func(string){})
    r.Close()
    if e!=nil{t.Fatal(e)}
    <-inputDone
    if sink.out.Len()!=5*2880*4{t.Fatal("wrong PCM duration",sink.out.Len())}
    if e=<-done;e!=nil{t.Fatal(e)}
}

 // The mock source starts a second read and will never return until its
 // per-turn context is canceled. The local fake server waits for that release
 // before sending TTS. No device, recording, credentials, or hosted service.
func TestAutoEndpointCancelsContextSource(t *testing.T){
 frames:=leonXFixture(t)
 waiting:=make(chan struct{})
 released:=make(chan struct{})
 calls:=0
 source:=func(ctx context.Context,p []byte)(int,error){
  calls++
  if calls==1{clear(p);return len(p),nil}
  close(waiting)
  <-ctx.Done()
  close(released)
  return 0,ctx.Err()
 }
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   if _,_,e=w.Read(ctx);e!=nil{return e}
   k,_,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("no first packet")}
   select{case <-waiting:case <-ctx.Done():return fmt.Errorf("source did not wait")}
   if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
   select{case <-released:case <-ctx.Done():return fmt.Errorf("endpoint did not release source")}
   if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 var out bytes.Buffer
 e=autoTurnWithSource(ctx,session,source,&out,func()bool{return true},func(string){})
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if out.Len()!=5*2880*4{t.Fatal("wrong PCM duration",out.Len())}
}

// Local mock only: delayed capture-stop acknowledgement must precede output.
func TestAutoPlaybackWaitsForSourceRelease(t *testing.T){
 frames:=leonXFixture(t)
 waiting:=make(chan struct{})
 released:=make(chan struct{})
 calls:=0
 source:=func(ctx context.Context,p []byte)(int,error){
  calls++
  if calls==1{clear(p);return len(p),nil}
  close(waiting)
  <-ctx.Done()
  // Model a producer whose asynchronous stop needs time to acknowledge.
  time.Sleep(40*time.Millisecond)
  close(released)
  return 0,ctx.Err()
 }
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   if _,_,e=w.Read(ctx);e!=nil{return e}
   k,_,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("no first packet")}
   select{case <-waiting:case <-ctx.Done():return fmt.Errorf("source did not wait")}
   if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 var out bytes.Buffer
 e=autoTurnWithIO(ctx,session,source,func(_ context.Context,b []byte)(int,error){
  select{case <-released:default:return 0,fmt.Errorf("playback began before source release")}
  return out.Write(b)
 },func()bool{return true},func(string){})
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if out.Len()!=5*2880*4{t.Fatal("wrong PCM duration",out.Len())}
}

 // Local-only integration of two sequential native-auto turns. The mock
 // connection accepts one hello, then exactly two listen/start events.
func TestAutoContextSourceTwoTurnsOneConnection(t *testing.T){
 testAutoContextSourceTwoTurns(t,func(context.Context)(bool,error){return true,nil},nil)
}
func testAutoContextSourceTwoTurns(t *testing.T, await func(context.Context)(bool,error), followupPCM []byte){
 t.Helper()
 testAutoContextSourceTwoTurnsWithPlayback(t,await,followupPCM,nil)
}
type testPlayback struct {
 prepare func()error
 write autoPCMWrite
 drain func()error
}
func testAutoContextSourceTwoTurnsWithPlayback(t *testing.T, await func(context.Context)(bool,error), followupPCM []byte, playback *testPlayback){
 t.Helper()
 testAutoContextSourceTwoTurnsMode(t,await,followupPCM,playback,false,false)
}

func TestAutoAcknowledgedDialogueTwoTurns(t *testing.T){
 for _,bad:=range []bool{false,true}{
  t.Run(fmt.Sprintf("bad_drain_%t",bad),func(t *testing.T){
   testAutoContextSourceTwoTurnsMode(t,func(context.Context)(bool,error){return true,nil},nil,nil,true,bad)
  })
 }
}

func testAutoContextSourceTwoTurnsMode(t *testing.T, await func(context.Context)(bool,error), followupPCM []byte, playback *testPlayback, acknowledged,badDrain bool){
 t.Helper()
 // Compare the exact fixture payloads at the local mock server. These
 // expected packets use a fresh encoder, with the existing client settings.
 var expected [][]byte
 if len(followupPCM)>0{
  if len(followupPCM)%1920!=0||len(followupPCM)>1920*10{t.Fatal("fixture packet alignment")}
  enc,e:=opus.NewEncoder(opus.WithChannels(1),opus.WithBitrate(24000),opus.WithApplication(opus.ApplicationVoIP))
  if e!=nil{t.Fatal(e)}
  for off:=0;off<len(followupPCM);off+=1920{
   pcm:=make([]int16,960)
   for j:=range pcm{pcm[j]=int16(binary.LittleEndian.Uint16(followupPCM[off+j*2:]))}
   buf:=make([]byte,1275)
   n,e:=enc.EncodeSILK(pcm,opus.BandwidthWideband,buf)
   if e!=nil||n<1||n>len(buf){t.Fatal("fixture encode",n,e)}
   expected=append(expected,buf[:n])
  }
 }
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),25*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   turns:=2
   if badDrain{turns=1}
   for i:=0;i<turns;i++{
    k,b,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageText{return fmt.Errorf("turn %d: no listen: %v",i,e)}
    var msg map[string]any
    wantMode:="auto";if acknowledged{wantMode="manual"}
     if json.Unmarshal(b,&msg)!=nil||msg["session_id"]!="fixture"||msg["type"]!="listen"||msg["state"]!="start"||msg["mode"]!=wantMode{return fmt.Errorf("turn %d: wrong listen",i)}
    count:=1
    if acknowledged{count=autoAckInputMax}
    if i==1&&len(expected)>0{count=len(expected)}
    for j:=0;j<count;j++{
     k,b,e=w.Read(ctx)
     if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("turn %d: missing packet %d",i,j)}
     if !acknowledged&&i==1&&len(expected)>0&&!bytes.Equal(b,expected[j]){return fmt.Errorf("fixture payload mismatch at packet %d",j)}
    }
    if acknowledged{
      k,b,e=w.Read(ctx);if e!=nil||k!=websocket.MessageText{return fmt.Errorf("turn %d: no manual stop",i)}
      if json.Unmarshal(b,&msg)!=nil||msg["type"]!="listen"||msg["state"]!="stop"{return fmt.Errorf("turn %d: wrong manual stop",i)}
     }
     if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
    if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
    for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
    if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"});e!=nil{return e}
   }
   return nil
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),27*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 var drained,waits int
 var out bytes.Buffer
 released:=0
 sourceMarks,drainMarks:=0,0
 open:=func(_ context.Context,i int)(autoPCMRead,autoPCMWrite,error){
  if i!=drained{return nil,nil,fmt.Errorf("turn %d started before previous drain",i)}
  calls:=0
  source:=func(ctx context.Context,b []byte)(int,error){
   calls++
   if acknowledged&&calls<=autoAckInputMax{clear(b);return len(b),nil}
   if i==1&&len(followupPCM)>0{
    off:=(calls-1)*1920
    if off<len(followupPCM){return copy(b,followupPCM[off:off+1920]),nil}
   }else if calls==1{clear(b);return len(b),nil}
   <-ctx.Done();return 0,ctx.Err()
  }
  out.Reset()
  if playback==nil{return source,autoLegacyWriter(&out),nil}
  if i>0{if e:=playback.prepare();e!=nil{return nil,nil,e}}
  return source,func(ctx context.Context,b []byte)(int,error){
   n,e:=playback.write(ctx,b)
   if e==nil&&n==len(b){_,e=out.Write(b)}
   return n,e
  },nil
 }
 drain:=func(_ context.Context,i int)error{
  if i!=drained{return fmt.Errorf("wrong drain order")}
  if out.Len()!=5*2880*4{return fmt.Errorf("wrong PCM duration %d",out.Len())}
  if playback!=nil{if e:=playback.drain();e!=nil{return e}}
  // Only the nil playback path simulates completion.
  drained++;return nil
 }
 wait:=func(ctx context.Context)(bool,error){
  if acknowledged&&(sourceMarks!=1||drainMarks!=1){return false,fmt.Errorf("follow-up before acknowledgements")}
  if drained!=1{return false,fmt.Errorf("follow-up armed before drain")}
  if _,ok:=ctx.Deadline();!ok{return false,fmt.Errorf("missing follow-up deadline")}
  waits++;return await(ctx)
 }
 var completed int
 if acknowledged{
  completed,e=autoDialogueAcknowledgedIO(ctx,session,2,func(c context.Context,i int)(autoAcknowledgedIO,error){
   source,sink,e:=open(c,i);if e!=nil{return autoAcknowledgedIO{},e}
   return autoAcknowledgedIO{read:source,write:func(c context.Context,b []byte)(int,error){
    if released!=i+1||sourceMarks!=i+1{return 0,fmt.Errorf("output before source acknowledgement")}
    return sink(c,b)
   },release:func(c context.Context)error{
    if e:=c.Err();e!=nil{return e}
    if released!=i{return fmt.Errorf("release order")};released++;return nil
   }},nil
  },func(c context.Context,i int)(string,error){
   if e:=drain(c,i);e!=nil{return "",e}
   frames:=out.Len()/4
   if badDrain{frames--}
   return fmt.Sprintf("PCM_PLAYBACK_DRAINED_FRAMES=%d\n",frames),nil
  },wait,func()bool{return true},func(k string){if k=="SOURCE_RELEASE_ACK"{sourceMarks++};if k=="PLAYBACK_DRAIN_ACK"{drainMarks++}})
 }else{completed,e=autoDialogueIO(ctx,session,2,open,drain,wait,func()bool{return true},func(string){})}
 if badDrain{
  if e==nil||!strings.Contains(e.Error(),"playback drain receipt mismatch")||completed!=0||waits!=0||released!=1||drainMarks!=0{t.Fatal(completed,waits,released,drainMarks,e)}
 }else{
  if e!=nil||completed!=2||waits!=1||drained!=2{t.Fatal(completed,waits,drained,e)}
  if acknowledged&&(sourceMarks!=2||drainMarks!=2){t.Fatal(sourceMarks,drainMarks)}
 }
 if e=<-done;e!=nil{t.Fatal(e)}
}

func TestAutoDialogueIdleExpires(t *testing.T){
 ctx,cancel:=context.WithTimeout(t.Context(),time.Second);defer cancel()
 ran,drained:=0,0
 completed,e:=autoDialogueWindow(ctx,2,10*time.Millisecond,func(context.Context,int)error{ran++;return nil},func(context.Context,int)error{drained++;return nil},func(ctx context.Context)(bool,error){<-ctx.Done();return false,ctx.Err()})
 if e!=nil||completed!=1||ran!=1||drained!=1{t.Fatal(completed,ran,drained,e)}
}
func TestAutoDialogueDrainErrorStops(t *testing.T){
 want:=fmt.Errorf("simulated drain failure")
 completed,e:=autoDialogue(t.Context(),2,func(context.Context,int)error{return nil},func(context.Context,int)error{return want},func(context.Context)(bool,error){t.Fatal("armed after drain error");return false,nil})
 if completed!=0||e!=want{t.Fatal(completed,e)}
}
func TestAutoDialogueFollowupUsesParentForTurn(t *testing.T){
 ctx,cancel:=context.WithTimeout(t.Context(),time.Second);defer cancel()
 completed,e:=autoDialogueWindow(ctx,2,100*time.Millisecond,func(c context.Context,i int)error{
  if c!=ctx{return fmt.Errorf("speech turn inherited short wait deadline")}
  return nil
 },func(context.Context,int)error{return nil},func(context.Context)(bool,error){return true,nil})
 if e!=nil||completed!=2{t.Fatal(completed,e)}
}

// Offline local server and synthetic PCM: a stalled sink must honor
// cancellation, and a canceled output cannot be reported as first audio.
func TestAutoContextSinkCancellation(t *testing.T){
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   if _,_,e=w.Read(ctx);e!=nil{return e}
   k,_,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("no first packet")}
   if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
   return w.Write(ctx,websocket.MessageBinary,frames[0])
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 calls:=0
 source:=func(ctx context.Context,b []byte)(int,error){
  calls++;if calls==1{clear(b);return len(b),nil}
  <-ctx.Done();return 0,ctx.Err()
 }
 entered:=false
 sink:=func(c context.Context,b []byte)(int,error){
  entered=true
  if len(b)==0{return 0,fmt.Errorf("empty output")}
  cancel()
  <-c.Done()
  return 0,c.Err()
 }
 var marks []string
 e=autoTurnWithIO(ctx,session,source,sink,func()bool{return true},func(m string){marks=append(marks,m)})
 if !entered||e!=context.Canceled{t.Fatal("sink cancellation",entered,e)}
 for _,m:=range marks{if strings.HasPrefix(m,"FIRST_AUDIO"){t.Fatal("false first audio")}}
 if e=<-done;e!=nil{t.Fatal(e)}
}

// Offline contract checks for exact PCM blocks and explicit EOF.
func TestAutoReadFullContract(t *testing.T){
 for _,c:=range []struct{name string;n int;e error;ok bool}{
  {"full",1920,nil,true},
  {"empty EOF",0,io.EOF,true},
  {"final partial",512,io.ErrUnexpectedEOF,true},
  {"short success",512,nil,false},
  {"empty success",0,nil,false},
  {"odd final",511,io.ErrUnexpectedEOF,false},
  {"oversized",1922,nil,false},
  {"negative",-2,nil,false},
  {"ambiguous EOF",512,io.EOF,false},
  {"empty partial",0,io.ErrUnexpectedEOF,false},
  {"full unexpected EOF",1920,io.ErrUnexpectedEOF,false},
  {"canceled",0,context.Canceled,false},
 }{
  t.Run(c.name,func(t *testing.T){
   e:=autoValidateRead(c.n,1920,c.e)
   if (e==nil)!=c.ok{t.Fatal(e)}
   if c.e==context.Canceled&&e!=context.Canceled{t.Fatal("lost cancellation")}
  })
 }
}

// Real anonymous OS pipe, synthetic bytes only. No microphone or remote
// service. A timeout poll must not lose partial PCM; cancel must release an
// idle reader while its writer is still open.
func TestAutoPipeReadFull(t *testing.T){
 r,w,e:=os.Pipe();if e!=nil{t.Fatal(e)};defer r.Close();defer w.Close()
 if _,e=w.Write([]byte{1,2});e!=nil{t.Fatal(e)}
 ctx,cancel:=context.WithTimeout(t.Context(),2*time.Second);defer cancel()
 go func(){time.Sleep(120*time.Millisecond);_,_=w.Write([]byte{3,4})}()
 b:=make([]byte,4)
 n,e:=autoPipeReadFull(ctx,r,b)
 if n!=4||e!=nil||!bytes.Equal(b,[]byte{1,2,3,4}){t.Fatal(n,e,b)}
 if _,e=w.Write([]byte{5,6});e!=nil{t.Fatal(e)}
 stopped,stop:=context.WithTimeout(t.Context(),120*time.Millisecond);defer stop()
 start:=time.Now()
 n,e=autoPipeReadFull(stopped,r,b)
 if n!=2||!errors.Is(e,context.DeadlineExceeded)||time.Since(start)>time.Second{t.Fatal(n,e)}
 if _,e=w.Write([]byte{7,8});e!=nil{t.Fatal(e)}
 if e=w.Close();e!=nil{t.Fatal(e)}
 n,e=autoPipeReadFull(ctx,r,b)
 if n!=2||e!=io.ErrUnexpectedEOF||!bytes.Equal(b[:2],[]byte{7,8}){t.Fatal(n,e,b)}
 n,e=autoPipeReadFull(ctx,r,b)
 if n!=0||e!=io.EOF{t.Fatal(n,e)}
}


func TestAutoDialogueGracefulGoodbye(t *testing.T){
 ran,drained,waited:=0,0,0
 n,e:=autoDialogueWindow(context.Background(),3,time.Second,func(_ context.Context,i int)error{ran++;if i==1{return autoServerEnd("goodbye",false,false,0)};return nil},func(context.Context,int)error{drained++;return nil},func(context.Context)(bool,error){waited++;return true,nil})
 if e!=nil||n!=1||ran!=2||drained!=1||waited!=1{t.Fatalf("n=%d e=%v ran=%d drained=%d waited=%d",n,e,ran,drained,waited)}
}
func TestAutoServerEndRejectsIncompleteReply(t *testing.T){
 for _,e:=range []error{autoServerEnd("goodbye",true,false,0),autoServerEnd("goodbye",false,true,0),autoServerEnd("goodbye",false,false,1),autoServerEnd("alert",false,false,0)}{if e==nil||errors.Is(e,errAutoSessionEnded){t.Fatal("incomplete reply or alert reported as normal closure")}}
}
func TestAutoDialogueGoodbyeDoesNotHideCancellation(t *testing.T){
 ctx,cancel:=context.WithCancel(context.Background());defer cancel()
 n,e:=autoDialogueWindow(ctx,1,time.Second,func(context.Context,int)error{cancel();return errAutoSessionEnded},func(context.Context,int)error{t.Fatal("unexpected drain");return nil},func(context.Context)(bool,error){return false,nil})
 if n!=0||!errors.Is(e,context.Canceled){t.Fatalf("n=%d e=%v",n,e)}
}

// Only synthetic PCM, no hardware or network. Both read handles must close.
func TestAutoCloseTurnInput(t *testing.T){
 r,w,e:=os.Pipe();if e!=nil{t.Fatal(e)};defer r.Close();defer w.Close()
 dup,e:=os.Open(fmt.Sprintf("/proc/self/fd/%d",r.Fd()));if e!=nil{t.Fatal(e)};defer dup.Close()
 if _,e=w.Write([]byte{1,2});e!=nil{t.Fatal(e)}
 if e=autoCloseTurnInput(dup,r);e!=nil{t.Fatal(e)}
 if _,e=w.Write([]byte{3,4});!errors.Is(e,syscall.EPIPE){t.Fatalf("reader still open: %v",e)}
 if e=autoCloseTurnInput(dup,r);e!=nil{t.Fatal(e)}
}


func TestAutoAcknowledgedIOWaitsForExternalRelease(t *testing.T){
 for _,fail:=range []bool{false,true}{t.Run(fmt.Sprintf("release_error_%t",fail),func(t *testing.T){
 frames:=leonXFixture(t)
 waiting:=make(chan struct{})
 released:=make(chan struct{})
 calls:=0
 source:=func(ctx context.Context,p []byte)(int,error){
  calls++
  if calls==1{clear(p);return len(p),nil}
  close(waiting)
  <-ctx.Done()
  // Model a producer whose asynchronous stop needs time to acknowledge.
  time.Sleep(40*time.Millisecond)
  close(released)
  return 0,ctx.Err()
 }
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),5*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   if _,_,e=w.Read(ctx);e!=nil{return e}
   k,_,e:=w.Read(ctx);if e!=nil||k!=websocket.MessageBinary{return fmt.Errorf("no first packet")}
   select{case <-waiting:case <-ctx.Done():return fmt.Errorf("source did not wait")}
   if e=leonXJSON(ctx,w,map[string]any{"type":"stt","text":"fixture"});e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"tts","state":"start"});e!=nil{return e}
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),6*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 var out bytes.Buffer
 ack:=false
 marked:=false
 var stageMarks []string
 releaseErr:=errors.New("fixture release failure")
 e=autoTurnWithAcknowledgedIO(ctx,session,source,func(_ context.Context,b []byte)(int,error){
  select{case <-released:default:return 0,fmt.Errorf("playback began before source release")}
  if !ack||!marked{return 0,fmt.Errorf("output before external acknowledgement")}
  return out.Write(b)
 },func(c context.Context)error{
  select{case <-released:default:return errors.New("sender not finished")}
  if fail{return releaseErr}
  if c.Err()!=nil{return c.Err()};ack=true;return nil
 },func()bool{return true},func(k string){stageMarks=append(stageMarks,k);if k=="SOURCE_RELEASE_ACK"{marked=true}})
 if fail{if !errors.Is(e,releaseErr)||out.Len()!=0||marked{t.Fatal(e,out.Len(),marked)};return}
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if out.Len()!=5*2880*4{t.Fatal("wrong PCM duration",out.Len())}
 // The first stream packet may arrive while source release is still in
 // progress; only the processed/write ordering is sequentially guaranteed.
 for _,prefix:=range []string{"TTS_START_MS=","SENDER_JOINED_MS=","OUTPUT_READY_MS=","FIRST_PACKET_READ_MS=","FIRST_PACKET_HANDLED_MS=","FIRST_PCM_WRITTEN_MS=","FIRST_AUDIO_MS="}{
  found:=false
  for _,m:=range stageMarks{if strings.HasPrefix(m,prefix){found=true;break}}
  if !found{t.Fatalf("missing R4 timing stage %s in %q",prefix,stageMarks)}
 }
 var previous int64=-1
 for _,prefix:=range []string{"TTS_START_MS=","SENDER_JOINED_MS=","OUTPUT_READY_MS=","FIRST_PACKET_HANDLED_MS=","FIRST_PCM_WRITTEN_MS=","FIRST_AUDIO_MS="}{
  var current int64=-1
  for _,m:=range stageMarks{if strings.HasPrefix(m,prefix){
   if _,err:=fmt.Sscanf(strings.TrimPrefix(m,prefix),"%d",&current);err!=nil{t.Fatal(err)}
   break
  }}
  if current<previous{t.Fatalf("R4 timing markers went backwards: %s %d < %d",prefix,current,previous)}
  previous=current
 }
 })}
}


func TestAutoVerifyPlaybackDrain(t *testing.T){
 for _,c:=range []struct{name,receipt string;n int;ok bool}{
  {"exact","PCM_PLAYBACK_DRAINED_FRAMES=4800\n",19200,true},
  {"exact_without_newline","PCM_PLAYBACK_DRAINED_FRAMES=4800",19200,true},
  {"partial","PCM_PLAYBACK_DRAINED_FRAMES=4799",19200,false},
  {"extra_frames","PCM_PLAYBACK_DRAINED_FRAMES=4801",19200,false},
  {"tts_stop","TTS_STOP",19200,false},
  {"empty","PCM_PLAYBACK_DRAINED_FRAMES=0",0,false},
  {"unaligned","PCM_PLAYBACK_DRAINED_FRAMES=1",5,false},
  {"over_limit","PCM_PLAYBACK_DRAINED_FRAMES=2880001",11520004,false},
  {"multiple_receipts","PCM_PLAYBACK_DRAINED_FRAMES=4800\nPCM_PLAYBACK_DRAINED_FRAMES=4800\n",19200,false},
 }{t.Run(c.name,func(t *testing.T){e:=autoVerifyPlaybackDrain(c.receipt,c.n);if (e==nil)!=c.ok{t.Fatal(e)}})}
}


func TestAutoSourceHandshake(t *testing.T){
 for _,c:=range []struct{name,receipt string;ok bool}{
  {"exact",autoSourceReceipt,true},
  {"truncated","JACOB_SOURCE_RELEASED_V1",false},
  {"wrong","JACOB_SOURCE_RELEASED_V2\n",false},
  {"extra",autoSourceReceipt+"x",false},
  {"empty","",false},
 }{t.Run(c.name,func(t *testing.T){
  stopRead,stopWrite,e:=os.Pipe();if e!=nil{t.Fatal(e)}
  defer stopRead.Close();defer stopWrite.Close()
  ackRead,ackWrite,e:=os.Pipe();if e!=nil{t.Fatal(e)}
  defer ackRead.Close();defer ackWrite.Close()
  done:=make(chan error,1)
  go func(){
   defer ackWrite.Close()
   var command [1]byte
   if _,e:=io.ReadFull(stopRead,command[:]);e!=nil{done<-e;return}
   if command[0]!='S'{done<-errors.New("wrong stop request");return}
   _,e:=io.WriteString(ackWrite,c.receipt);done<-e
  }()
  ctx,cancel:=context.WithTimeout(t.Context(),time.Second);defer cancel()
  e=autoRequestSourceRelease(ctx,stopWrite,ackRead)
  if (e==nil)!=c.ok{t.Fatal(e)}
  if e=<-done;e!=nil{t.Fatal(e)}
 })}
}


// Regression: after 7.2 s of locally bounded manual input, the producer
// MUST be stopped/acknowledged on the listen.stop boundary, not on tts.start.
// The fixture refuses to send TTS until the source is released. The previous
// implementation deadlocked here and the real Rust queue overflowed.
func TestAutoAckFirstSourceReleasedOnManualStopBeforeBackendTTS(t *testing.T){
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 stopObserved:=make(chan struct{})
 sourceReleased:=make(chan struct{})
 playerStarted:=make(chan struct{})
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),13*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   k,b,e:=w.Read(ctx)
   var msg map[string]any
   if e!=nil||k!=websocket.MessageText||json.Unmarshal(b,&msg)!=nil||
      msg["mode"]!="manual"||msg["state"]!="start"{return fmt.Errorf("manual listen start missing")}
   count:=0
   for{
    k,b,e=w.Read(ctx);if e!=nil{return e}
    if k==websocket.MessageBinary{if len(b)==0{return fmt.Errorf("empty PCM")};count++;continue}
    if json.Unmarshal(b,&msg)!=nil||msg["type"]!="listen"||msg["state"]!="stop"{
     return fmt.Errorf("bad manual stop")
    }
    if count!=autoAckInputMax{return fmt.Errorf("sent %d of %d frames",count,autoAckInputMax)}
    close(stopObserved)
    break
   }
   // Explicitly refuse cloud reply until source is released.
   select{case <-sourceReleased:case <-ctx.Done():return fmt.Errorf("capture not released after listen.stop")}
   select{case <-playerStarted:return fmt.Errorf("ALSA player started before backend TTS");default:}
   for _,m:=range []map[string]any{
    {"type":"stt","text":"fixture"},
    {"type":"tts","state":"start"},
    {"type":"tts","state":"sentence_start","text":"fixture answer"},
   }{
    if e=leonXJSON(ctx,w,m);e!=nil{return e}
   }
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),15*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 released:=false
 releaseCalls:=0
 playerStarts:=0
 written:=0
 marks:=[]string{}
 var marksMu sync.Mutex
 mark:=func(x string){marksMu.Lock();marks=append(marks,x);marksMu.Unlock()}
 e=autoTurnWithSeparatePlayerStart(ctx,session,
  func(_ context.Context,b []byte)(int,error){clear(b);return len(b),nil},
  func(_ context.Context,b []byte)(int,error){
   if !released||playerStarts!=1{return 0,fmt.Errorf("PCM playback before capture ACK / TTS start")}
   written+=len(b);return len(b),nil
  },
  func(_ context.Context)error{
   // Client must WRITE listen.stop first. The server may not yet have
   // READ it: these happen on different goroutines, so do not assert an
   // impossible receive-before-release ordering in the fixture.
   releaseCalls++;released=true;close(sourceReleased);return nil
  },
  func(context.Context)error{
   playerStarts++;close(playerStarted);return nil
  },
  func()bool{return true},
  mark)
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if releaseCalls!=1||playerStarts!=1||written!=5*2880*4{
  t.Fatalf("release %d, playerStarts %d, output %d",releaseCalls,playerStarts,written)
 }
 marksMu.Lock();joined:=strings.Join(marks,",");marksMu.Unlock()
 for _,want:=range []string{"INPUT_STOP_SENT","SOURCE_RELEASE_TRIGGER_INPUT_END","SOURCE_RELEASE_ACK","TTS_START_MS="}{
  if !strings.Contains(joined,want){t.Fatalf("missing %s in %s",want,joined)}
 }
 if strings.Contains(joined,"SOURCE_RELEASE_TRIGGER_TTS_START"){t.Fatal("released only on TTS; deadlock possible")}
 if strings.Index(joined,"INPUT_STOP_SENT")>strings.Index(joined,"SOURCE_RELEASE_TRIGGER_INPUT_END"){
  t.Fatal("released before client finished sending listen.stop")
 }
}

// Negative: release failure on the manual listen.stop boundary prevents
// playback and returns the original error without trying a second release.
func TestAutoAckInputStopReleaseFailureFailsClosed(t *testing.T){
 done:=make(chan error,1)
 backendHold:=make(chan struct{})
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),12*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   if _,_,e=w.Read(ctx);e!=nil{return e}
   for{
    kind,b,e:=w.Read(ctx);if e!=nil{return e}
    if kind==websocket.MessageBinary{continue}
    var msg map[string]any
    if json.Unmarshal(b,&msg)!=nil{return fmt.Errorf("bad input message")}
    if msg["state"]=="stop"&&msg["type"]=="listen"{<-backendHold;return nil}
   }
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),14*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 releaseErr:=errors.New("mock stop receipt missing")
 calls,written:=0,0
 e=autoTurnWithAcknowledgedIO(ctx,session,
  func(_ context.Context,b []byte)(int,error){clear(b);return len(b),nil},
  func(_ context.Context,b []byte)(int,error){written+=len(b);return len(b),nil},
  func(context.Context)error{calls++;return releaseErr},
  func()bool{return true},
  func(string){})
 close(backendHold)
 if !errors.Is(e,releaseErr){t.Fatalf("expected release error, got %v",e)}
 if calls!=1||written!=0{t.Fatalf("unsafe fallback to playback: release=%d wrote=%d",calls,written)}
 if e=<-done;e!=nil{t.Fatal(e)}
}

// The delayed synthetic backend refuses to answer until the explicit
// listen-stop event. It reproduces a no-server-VAD one-turn path without hardware.
func TestAutoAckManualStopCompletesDelayedBackend(t *testing.T){
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),13*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   k,b,e:=w.Read(ctx)
   var msg map[string]any
   if e!=nil||k!=websocket.MessageText||json.Unmarshal(b,&msg)!=nil||msg["mode"]!="manual"||msg["state"]!="start"{return fmt.Errorf("expected manual listen start")}
   seen:=0
   for{
    k,b,e=w.Read(ctx);if e!=nil{return e}
    if k==websocket.MessageBinary {
     if len(b)==0 {return fmt.Errorf("empty PCM frame")}
     seen++;continue
    }
    if json.Unmarshal(b,&msg)!=nil||msg["state"]!="stop"||msg["type"]!="listen" {return fmt.Errorf("unexpected listen event")}
    if seen!=autoAckInputMax{return fmt.Errorf("got %d PCM frames, expected %d",seen,autoAckInputMax)}
    break
   }
   for _,m:=range []map[string]any{{"type":"stt","text":"fixture"},{"type":"tts","state":"start"},{"type":"tts","state":"sentence_start","text":"fixture answer"}}{
    if e=leonXJSON(ctx,w,m);e!=nil{return e}
   }
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),15*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 released:=false
 written:=0
 var marks []string
 e=autoTurnWithAcknowledgedIO(ctx,session,
  func(_ context.Context,b []byte)(int,error){clear(b);return len(b),nil},
  func(_ context.Context,b []byte)(int,error){if !released{return 0,fmt.Errorf("played before source release")};written+=len(b);return len(b),nil},
  func(context.Context)error{released=true;return nil},
  func()bool{return true},
  func(k string){marks=append(marks,k)})
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if !released||written!=5*2880*4{t.Fatalf("missing release or PCM: %v %d",released,written)}
 if !strings.Contains(strings.Join(marks,","),"INPUT_STOP_SENT"){t.Fatalf("no explicit stop marker: %v",marks)}
}


func TestAutoAckSpeechEndPolicy(t *testing.T){
 loud:=make([]int16,960)
 for i:=range loud{loud[i]=1500}
 quiet:=make([]int16,960)
 t.Run("short_speech_ends_early_after_quiet_tail",func(t *testing.T){
  d:=autoAckSpeechEnd{}
  for i:=0;i<10;i++{if done,_:=d.accept(loud);done{t.Fatal("premature")}}
  for i:=10;i<autoAckMinFrames-1;i++{if done,_:=d.accept(quiet);done{t.Fatal("early stop")}}
  if done,reason:=d.accept(quiet);!done||reason!="silence"{t.Fatalf("got %v %q",done,reason)}
 })
 t.Run("silent_fallback_unchanged",func(t *testing.T){
  d:=autoAckSpeechEnd{}
  for i:=1;i<autoAckInputMax;i++{if done,_:=d.accept(quiet);done{t.Fatalf("premature at %d",i)}}
  if done,reason:=d.accept(quiet);!done||reason!="fallback"{t.Fatalf("got %v %q",done,reason)}
 })
 t.Run("pause_shorter_than_quiet_tail_does_not_cut",func(t *testing.T){
  d:=autoAckSpeechEnd{}
  for i:=0;i<25;i++{d.accept(loud)}
  for i:=0;i<autoAckQuietFrames-1;i++{if done,_:=d.accept(quiet);done{t.Fatal("cut in a pause")}}
  if done,_:=d.accept(loud);done{t.Fatal("cut as speech resumed")}
  for i:=0;i<autoAckQuietFrames-1;i++{if done,_:=d.accept(quiet);done{t.Fatal("short pause")}}
  if done,reason:=d.accept(quiet);!done||reason!="silence"{t.Fatalf("got %v %q",done,reason)}
 })
 t.Run("sustained_speech_extends_beyond_7_seconds_then_caps",func(t *testing.T){
  d:=autoAckSpeechEnd{}
  for i:=1;i<autoAckHardMax;i++{if done,_:=d.accept(loud);done{t.Fatalf("cut at %d",i)}}
  if done,reason:=d.accept(loud);!done||reason!="ceiling"{t.Fatalf("got %v %q",done,reason)}
 })
 t.Run("subthreshold_voice_falls_back_instead_of_waiting_forever",func(t *testing.T){
  d:=autoAckSpeechEnd{}
  for i:=range loud{loud[i]=200}
  for i:=1;i<autoAckInputMax;i++{if done,_:=d.accept(loud);done{t.Fatal("too soon")}}
  if done,reason:=d.accept(loud);!done||reason!="fallback"{t.Fatalf("got %v %q",done,reason)}
 })
}

func TestAutoAckSilenceEndTriggersLiveProtocolResponse(t *testing.T){
 frames:=leonXFixture(t)
 done:=make(chan error,1)
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   ctx,cancel:=context.WithTimeout(r.Context(),8*time.Second);defer cancel()
   if _,_,e=w.Read(ctx);e!=nil{return e}
   if e=leonXJSON(ctx,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   k,b,e:=w.Read(ctx)
   var msg map[string]any
   if e!=nil||k!=websocket.MessageText||json.Unmarshal(b,&msg)!=nil||msg["mode"]!="manual"||msg["state"]!="start"{return fmt.Errorf("missing manual listen")}
   n:=0
   for{
    k,b,e=w.Read(ctx);if e!=nil{return e}
    if k==websocket.MessageBinary{if len(b)==0{return fmt.Errorf("empty PCM packet")};n++;continue}
    if json.Unmarshal(b,&msg)!=nil||msg["state"]!="stop"||msg["type"]!="listen" {return fmt.Errorf("unexpected manual event")}
    if n!=autoAckMinFrames{return fmt.Errorf("first stop after %d packets, expected %d",n,autoAckMinFrames)}
    break
   }
   for _,m:=range []map[string]any{{"type":"stt","text":"fixture"},{"type":"tts","state":"start"},{"type":"tts","state":"sentence_start","text":"fixture response"}}{
    if e=leonXJSON(ctx,w,m);e!=nil{return e}
   }
   for _,p:=range frames{if e=w.Write(ctx,websocket.MessageBinary,p);e!=nil{return e}}
   return leonXJSON(ctx,w,map[string]any{"type":"tts","state":"stop"})
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(context.Background(),9*time.Second);defer cancel()
 session,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer session.Close()
 calls:=0;released:=false;written:=0;var marks []string
 e=autoTurnWithAcknowledgedIO(ctx,session,
  func(_ context.Context,b []byte)(int,error){
   calls++;clear(b)
   if calls<=10{for i:=0;i<len(b);i+=2{binary.LittleEndian.PutUint16(b[i:],1500)}}
   return len(b),nil
  },
  func(_ context.Context,b []byte)(int,error){if !released{return 0,fmt.Errorf("played before release")};written+=len(b);return len(b),nil},
  func(context.Context)error{released=true;return nil},
  func()bool{return true},
  func(k string){marks=append(marks,k)})
 if e!=nil{t.Fatal(e)}
 if e=<-done;e!=nil{t.Fatal(e)}
 if !released||written!=5*2880*4{t.Fatalf("source not released or wrong PCM: released=%v written=%d",released,written)}
 all:=strings.Join(marks,",")
 for _,want:=range []string{"INPUT_END_SILENCE","INPUT_STOP_SENT","SOURCE_RELEASE_ACK"}{
  if !strings.Contains(all,want){t.Fatalf("missing %s: %v",want,marks)}
 }
}


// No audio content is logged, saved or sent by this scalar-only fixture.
// The first-input numeric profile differentiates soft processed VQE output
// from a server-side recognition/closing problem without moving the gate.
func TestR4FirstInputNumericEnvelopeHasCorrectRanges(t *testing.T){
 d:=autoAckSpeechEnd{}
 feed:=func(level int16,frames int){
  b:=make([]int16,960)
  for i:=range b{b[i]=level}
  for i:=0;i<frames;i++{d.accept(b)}
 }
 feed(0,10)
 feed(100,10)
 feed(460,10)
 if d.frames!=30||d.envelopePeak!=460||d.envelopeSum/int64(d.frames)!=186{
  t.Fatalf("unexpected amplitude envelope count/mean/peak: %+v",d)
 }
 if d.nonzero!=20||d.above50!=20||d.above200!=10||d.above450!=10||d.voiced!=10{
  t.Fatalf("wrong bins: %+v",d)
 }
 summary:=d.numericSummary()
 for _,want:=range []string{"INPUT_NUMERIC_FRAMES=30","INPUT_NUMERIC_MEAN=186",
  "INPUT_NUMERIC_PEAK=460","INPUT_NUMERIC_NONZERO=20",
  "INPUT_NUMERIC_ABOVE50=20","INPUT_NUMERIC_ABOVE200=10",
  "INPUT_NUMERIC_ABOVE450=10","INPUT_NUMERIC_VOICED=10"}{
  if !strings.Contains(summary,want){t.Fatalf("missing %s from %s",want,summary)}
 }
 if strings.Contains(summary,"fixture speech")||strings.Contains(summary,"pcm="){
  t.Fatal("audio content leaked")
 }
}
func TestR4FirstInputAllSilenceRemainsFallback(t *testing.T){
 d:=autoAckSpeechEnd{}
 pcm:=make([]int16,960)
 var done bool; var reason string
 for i:=0;i<autoAckInputMax;i++{done,reason=d.accept(pcm)}
 if !done||reason!="fallback"||d.voiced!=0||d.envelopePeak!=0||d.nonzero!=0{
  t.Fatalf("silence did not preserve explicit bounded fallback: %+v %v %v",d,done,reason)
 }
}
func TestR4ServerEOFWithoutSTTAfterListenStopFailsClosed(t *testing.T){
 // Emulates only the observed sequence: remote closes WebSocket after a
 // bounded manual input stop with no STT/TTS. Never claim backend root cause.
 done:=make(chan error,1)
 sourceReleased:=make(chan struct{})
 srv:=httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter,r *http.Request){
  done<-func()error{
   w,e:=websocket.Accept(rw,r,nil);if e!=nil{return e};defer w.CloseNow()
   c,cancel:=context.WithTimeout(r.Context(),13*time.Second);defer cancel()
   if _,_,e=w.Read(c);e!=nil{return e}
   if e=leonXJSON(c,w,map[string]any{"type":"hello","session_id":"fixture","audio_params":map[string]any{"sample_rate":16000}});e!=nil{return e}
   kind,b,e:=w.Read(c);if e!=nil{return e}
   var msg map[string]any
   if kind!=websocket.MessageText||json.Unmarshal(b,&msg)!=nil||
     msg["state"]!="start"||msg["mode"]!="manual"{
    return errors.New("expected manual start")
   }
   frames:=0
   for{
    kind,b,e=w.Read(c);if e!=nil{return e}
    if kind==websocket.MessageBinary{frames++;continue}
    if kind!=websocket.MessageText||json.Unmarshal(b,&msg)!=nil{return errors.New("bad websocket frame")}
    if msg["state"]=="stop"&&msg["type"]=="listen"{break}
    return errors.New("unexpected control frame")
   }
   if frames!=autoAckInputMax{return fmt.Errorf("frames sent %d expected %d",frames,autoAckInputMax)}
   // Model the actual order: our source-release ACK is complete BEFORE
   // remote EOF. Avoid imposing race-dependent test event scheduling.
   select{case <-sourceReleased:case <-c.Done():return errors.New("source not released before remote EOF")}
   // Test privacy: an unexpected server event can carry arbitrary
   // payload, but only its safe whitelisted category may reach logs.
   if e=leonXJSON(c,w,map[string]any{"type":"error","message":"private-fixture-speech"});e!=nil{return e}
   // Abrupt close intentionally reproduces reported EOF, NOT the specific
   // real backend reason. Keep the test local.
   return nil
  }()
 }))
 defer srv.Close()
 ctx,cancel:=context.WithTimeout(t.Context(),15*time.Second);defer cancel()
 sess,e:=leonXOpenSession(ctx,leonXConfig{URL:"ws"+strings.TrimPrefix(srv.URL,"http"),Token:"fixture",MAC:"fixture",UUID:"fixture"})
 if e!=nil{t.Fatal(e)};defer sess.Close()
 var mu sync.Mutex
 var marks []string
 mark:=func(x string){mu.Lock();marks=append(marks,x);mu.Unlock()}
 released,started,written:=0,0,0
 e=autoTurnWithSeparatePlayerStart(ctx,sess,
  func(_ context.Context,b []byte)(int,error){clear(b);return len(b),nil},
  func(_ context.Context,b []byte)(int,error){written+=len(b);return len(b),nil},
  func(context.Context)error{released++;close(sourceReleased);return nil},
  func(context.Context)error{started++;return nil},
  func()bool{return true},
  mark)
 if e==nil{t.Fatal("remote vanished without STT; must fail closed")}
 if serverErr:=<-done;serverErr!=nil{t.Fatalf("mock server: %v",serverErr)}
 if released!=1||started!=0||written!=0{
  t.Fatalf("must release source exactly once and never start playback: released=%d started=%d wrote=%d",
   released,started,written)
 }
 mu.Lock();logs:=strings.Join(marks,",");mu.Unlock()
 for _,want:=range []string{
  "INPUT_END_FALLBACK","INPUT_NUMERIC_FRAMES=120",
  "INPUT_NUMERIC_MEAN=0","INPUT_STOP_SENT","SOURCE_RELEASE_ACK",
  "BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=","BACKEND_UNEXPECTED_EVENT_KIND=error",
  "BACKEND_FIRST_AFTER_STOP_MS=","BACKEND_FIRST_AFTER_STOP_KIND=error",
  "BACKEND_LAST_EVENT_KIND=error","BACKEND_EOF_AFTER_STOP_MS=",
  "INPUT_OPUS_SENT_PACKETS=120","INPUT_OPUS_SENT_BYTES="}{
  if !strings.Contains(logs,want){t.Fatalf("missing %s from %s",want,logs)}
 }
 if strings.Contains(logs,"private-fixture-speech"){
  t.Fatal("untrusted backend message leaked into diagnostic log")
 }
}


func TestR4TransportDiagnosticEventCategoriesRedactUntrustedText(t *testing.T){
 for _,tc:=range []struct{
  kind,state,want string
 }{
  {"stt","","stt"},{"tts","start","tts_start"},
  {"tts","stop","tts_stop"},{"tts","sentence_start","tts_sentence"},
  {"tts","private-speech-content","tts_other"},
  {"llm","","llm"},{"error","","error"},{"arbitrary-server-type","","other"},
  {"goodbye","","goodbye"},
 }{
  got:=autoDiagnosticMessageKind(tc.kind,tc.state)
  if got!=tc.want{t.Fatalf("%v got=%s",tc,got)}
  if strings.Contains(got,"private"){t.Fatal("untrusted event contents leaked")}
 }
 if got:=autoDiagnosticEventKind(websocket.MessageBinary,[]byte("private-audio"),nil);got!="audio"{
  t.Fatal("audio frame must not log payload",got)
 }
 if got:=autoDiagnosticEventKind(websocket.MessageText,[]byte("not json"),nil);got!="malformed"{
  t.Fatal("malformed event must not log payload",got)
 }
 e:=io.EOF
 if got:=autoDiagnosticEventKind(websocket.MessageText,[]byte(`{"type":"stt","text":"private-name"}`),e);got!="read_error"{
  t.Fatal("EOF must be an error category",got)
 }
 for _,raw:=range []string{
  `{"type":"stt","text":"private-name"}`",
  `{"type":"tts","state":"start","text":"private-name"}`",
  `{"type":"unexpected","text":"private-name"}`",
 }{
  got:=autoDiagnosticEventKind(websocket.MessageText,[]byte(raw),nil)
  if strings.Contains(got,"private")||strings.Contains(got,"name"){
   t.Fatalf("untrusted server payload leaked: %s",got)
  }
 }
}
