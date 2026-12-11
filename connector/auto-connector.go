package main

// Explicitly activated, bounded single native-auto turn. Input S16LE mono
// 16kHz, output streaming S16LE stereo 48kHz. No text/audio/secret logging.
import (
 "bytes"
 "context"
 "encoding/binary"
 "encoding/json"
 "errors"
 "fmt"
 "io"
 "os"
 "strings"
 "sync"
 "sync/atomic"
 "time"
 "github.com/coder/websocket"
 opus "github.com/skrashevich/go-opus"
)
// Stable, bounded event classifications for diagnostic logs: never emit
// speech text, server JSON values, custom message names or raw payloads.
func autoDiagnosticMessageKind(kind,state string)string{
 switch kind{
 case "stt","hello","listen","llm","system","error","alert","goodbye","mcp":
  return kind
 case "tts":
  switch state{
  case "start":return "tts_start"
  case "stop":return "tts_stop"
  case "sentence_start":return "tts_sentence"
  default:return "tts_other"
  }
 default:return "other"
 }
}
func autoDiagnosticEventKind(kind websocket.MessageType,payload []byte,err error)string{
 if err!=nil{return "read_error"}
 if kind==websocket.MessageBinary{return "audio"}
 if kind!=websocket.MessageText{return "other"}
 var msg leonXMessage
 if json.Unmarshal(payload,&msg)!=nil{return "malformed"}
 return autoDiagnosticMessageKind(msg.Type,msg.State)
}

var errAutoSessionEnded=errors.New("server closed idle session")
// A goodbye without an unfinished response is a normal end, not a reply.
func autoServerEnd(kind string,heard,tts bool,samples int)error{
 if kind=="goodbye"&&!heard&&!tts&&samples==0{return errAutoSessionEnded}
 if kind=="goodbye"{return errors.New("server ended incomplete turn")}
 return errors.New("server ended")
}
const autoInputMax=334 // 20.04s maximum submitted audio
// No detected speech: keep the previously proven 7.2 s manual-stop fallback.
const autoAckInputMax=120
// When a speech envelope is detected, keep recording until a quiet tail or
// a safe 16.2 s hard cap, without changing the existing XiaoZhi protocol.
const autoAckHardMax=270
const autoAckMinFrames=40
const autoAckQuietFrames=18
const autoAckMinVoicedFrames=6
const autoAckAbsGate=450

type autoAckSpeechEnd struct {
 frames,voiced,quiet int
 // Aggregate numeric-only diagnostics. Never keep PCM or speech text.
 // Envelope is mean absolute 16kHz S16LE input per 60ms Opus frame.
 envelopeSum,envelopePeak int64
 above50,above200,above450,nonzero int
}
func (d *autoAckSpeechEnd) numericSummary()string{
 var mean int64
 if d.frames>0{mean=d.envelopeSum/int64(d.frames)}
 return fmt.Sprintf("INPUT_NUMERIC_FRAMES=%d INPUT_NUMERIC_MEAN=%d INPUT_NUMERIC_PEAK=%d INPUT_NUMERIC_NONZERO=%d INPUT_NUMERIC_ABOVE50=%d INPUT_NUMERIC_ABOVE200=%d INPUT_NUMERIC_ABOVE450=%d INPUT_NUMERIC_VOICED=%d",
  d.frames,mean,d.envelopePeak,d.nonzero,d.above50,d.above200,d.above450,d.voiced)
}
// Deliberately conservative amplitude gate for an *experimental* single-turn
// optimizer. No PCM or transcript is retained. The silent fallback preserves
// the existing proven fixed-window behavior if the microphone level is low.
func (d *autoAckSpeechEnd) accept(pcm []int16)(bool,string){
 d.frames++
 var sum int64
 for _,v:=range pcm{n:=int64(v);if n<0{n=-n};sum+=n}
 var level int64
 if len(pcm)>0{level=sum/int64(len(pcm))}
 d.envelopeSum+=level
 if level>d.envelopePeak{d.envelopePeak=level}
 if level>0{d.nonzero++}
 if level>=50{d.above50++}
 if level>=200{d.above200++}
 if level>=autoAckAbsGate{d.above450++}
 loud:=len(pcm)>0&&level>=autoAckAbsGate
 if loud{d.voiced++;d.quiet=0}else if d.voiced>=autoAckMinVoicedFrames{d.quiet++}
 if d.frames>=autoAckMinFrames&&d.voiced>=autoAckMinVoicedFrames&&d.quiet>=autoAckQuietFrames{return true,"silence"}
 if d.frames>=autoAckInputMax&&d.voiced<autoAckMinVoicedFrames{return true,"fallback"}
 if d.frames>=autoAckHardMax{return true,"ceiling"}
 return false,""
}
const autoReplyMax=48000*60 // bounded decoded audio, not the follow-up timer
func autoUnmuted()bool{b,e:=os.ReadFile("/sys/class/gpio/gpio414/value");return e==nil&&bytes.Equal(bytes.TrimSpace(b),[]byte("1"))}
// The legacy reader remains supported. A future in-process PCM source can
// instead honor a per-turn context, without closing its underlying producer.
type autoPCMRead func(context.Context,[]byte)(int,error)

// Local stream input only. Read deadlines prevent an idle pipe from
// stranding the sender after the protocol endpoint. Preserve partial bytes
// between deadline polls; cancellation is not EOF or a padded PCM frame.
func autoPipeReadFull(ctx context.Context,f *os.File,b []byte)(int,error){
 n:=0
 defer f.SetReadDeadline(time.Time{})
 for n<len(b){
  if e:=ctx.Err();e!=nil{return n,e}
  d:=time.Now().Add(50*time.Millisecond)
  if end,ok:=ctx.Deadline();ok&&end.Before(d){d=end}
  if e:=f.SetReadDeadline(d);e!=nil{return n,e}
  k,e:=f.Read(b[n:]);n+=k
  if e2:=ctx.Err();e2!=nil{return n,e2}
  if n==len(b){return n,nil}
  if errors.Is(e,os.ErrDeadlineExceeded){continue}
  if e==io.EOF&&n>0{return n,io.ErrUnexpectedEOF}
  if e!=nil{return n,e}
  if k==0{return n,io.ErrNoProgress}
 }
 return n,nil
}

// Validate the read-full callback contract before interpreting the PCM.
// A short successful read is not an end-of-input signal. Never silently
// treat missing samples as silence; only explicit final partial input may
// be padded, preserving the legacy io.ReadFull behavior.
func autoValidateRead(n,capacity int,e error)error{
 if n<0||n>capacity||n%2!=0{return errors.New("invalid PCM size")}
 if e==nil&&n==capacity{return nil}
 if e==io.EOF&&n==0{return nil}
 if e==io.ErrUnexpectedEOF&&n>0&&n<capacity{return nil}
 if e!=nil&&e!=io.EOF&&e!=io.ErrUnexpectedEOF{return e}
 return errors.New("invalid PCM read-full result")
}

// A context-aware sink must return promptly on cancellation; it owns any
// internal buffering. A completed write is not evidence of acoustic playback.
type autoPCMWrite func(context.Context,[]byte)(int,error)
func autoLegacyWriter(w io.Writer)autoPCMWrite{return func(_ context.Context,b []byte)(int,error){return w.Write(b)}}
func autoTurn(ctx context.Context,s *leonXSession,input io.Reader,output io.Writer,allowed func()bool,mark func(string))error{
 return autoTurnCore(ctx,s,func(_ context.Context,b []byte)(int,error){return io.ReadFull(input,b)},autoLegacyWriter(output),allowed,mark,false)
}
func autoTurnWithSource(ctx context.Context,s *leonXSession,read autoPCMRead,output io.Writer,allowed func()bool,mark func(string))error{
 return autoTurnCore(ctx,s,read,autoLegacyWriter(output),allowed,mark,true)
}
func autoTurnWithIO(ctx context.Context,s *leonXSession,read autoPCMRead,write autoPCMWrite,allowed func()bool,mark func(string))error{
 return autoTurnCore(ctx,s,read,write,allowed,mark,true)
}
// A successful context-aware turn must finish its sender and reader before
// the caller can reuse the connection. The legacy blocking reader is
// deliberately excluded from the reusable-source contract.
func autoTurnCore(ctx context.Context,s *leonXSession,read autoPCMRead,output autoPCMWrite,allowed func()bool,mark func(string),joinSender bool)error{
 return autoTurnCoreEvents(ctx,s,read,output,allowed,mark,joinSender,nil)
}

// Optional synchronous event observer, used by the synthetic adapter.
// Existing callers retain the original behavior. Never log recognized text.
type autoEventObserver func(kind,text string)error
func autoTurnCoreEvents(ctx context.Context,s *leonXSession,read autoPCMRead,output autoPCMWrite,allowed func()bool,mark func(string),joinSender bool,observe autoEventObserver)error{
 return autoTurnCoreEventsMode(ctx,s,read,output,allowed,mark,joinSender,observe,false)
}
// Explicitly acknowledged single-turn mode has a bounded manual input window.
// A manual stop tells XiaoZhi the question is complete even without server VAD.
func autoTurnCoreEventsMode(ctx context.Context,s *leonXSession,read autoPCMRead,output autoPCMWrite,allowed func()bool,mark func(string),joinSender bool,observe autoEventObserver,explicitEnd bool)error{
 if !allowed(){return errors.New("muted")}
 mode:="auto"
 maxFrames:=autoInputMax
 if explicitEnd {mode="manual";maxFrames=autoAckHardMax}
 if err:=leonXJSON(ctx,s.w,map[string]any{"session_id":s.id,"type":"listen","state":"start","mode":mode});err!=nil{return err}
 start:=time.Now()
 // Numeric-only transport audit. Counters do not inspect or store audio or
 // server payloads. Safe across sender and event-loop goroutines.
 var opusPackets,opusBytes atomic.Uint64
 var stopAtUnixNs atomic.Int64
 defer func(){
  mark(fmt.Sprintf("INPUT_OPUS_SENT_PACKETS=%d",opusPackets.Load()))
  mark(fmt.Sprintf("INPUT_OPUS_SENT_BYTES=%d",opusBytes.Load()))
 }()
 stamp:=func(k string){mark(fmt.Sprintf("%s_MS=%d",k,time.Since(start).Milliseconds()))}
 stop:=make(chan struct{})
 // The manual input may stop before cloud STT/TTS arrives. The caller must
 // release the physical source once listen.stop is on the wire, or a full
 // capture queue will abort while the server is still processing the turn.
 inputStopped:=make(chan struct{},1)
 var once sync.Once
 inputCtx,cancelInput:=context.WithCancel(ctx)
 halt:=func(){once.Do(func(){close(stop);cancelInput()})}
 defer halt()
 errs:=make(chan error,1)
 senderDone:=make(chan struct{})
 // The context-aware source can release a blocked read at the endpoint.
 // The legacy io.Reader adapter still needs its owner to close a blocked pipe.
 go func(){
  defer close(senderDone)
  enc,e:=opus.NewEncoder(opus.WithChannels(1),opus.WithBitrate(24000),opus.WithApplication(opus.ApplicationVoIP))
  if e!=nil{errs<-e;return}
  b:=make([]byte,1920); pcm:=make([]int16,960); packet:=make([]byte,1275)
  next:=time.Now()
  detector:=autoAckSpeechEnd{}
  endInput:=func()error{
   if !explicitEnd{return nil}
   e:=leonXJSON(ctx,s.w,map[string]any{"session_id":s.id,"type":"listen","state":"stop"})
   if e==nil{
    stopAtUnixNs.Store(time.Now().UnixNano())
    mark("INPUT_STOP_SENT")
    // Buffered: input goroutine never waits for cloud TTS while holding the
    // producer open; release remains on the existing main turn goroutine.
    select{case inputStopped<-struct{}{}:default:}
   }
   return e
  }
  for i:=0;i<maxFrames;i++{
   select{case <-stop:errs<-nil;return;case <-ctx.Done():errs<-ctx.Err();return;default:}
   clear(b)
   n,e:=read(inputCtx,b)
   select{case <-stop:errs<-nil;return;default:}
   if inputCtx.Err()!=nil{errs<-inputCtx.Err();return}
   if invalid:=autoValidateRead(n,len(b),e);invalid!=nil{errs<-invalid;return}
   if n==0&&e==io.EOF{errs<-endInput();return}
   for j:=range pcm{pcm[j]=int16(binary.LittleEndian.Uint16(b[j*2:]))}
   z,e2:=enc.EncodeSILK(pcm,opus.BandwidthWideband,packet)
   if e2!=nil||z<1||z>len(packet){errs<-errors.New("encode");return}
   delay:=time.Until(next);if delay<0{delay=0}
   timer:=time.NewTimer(delay)
   select{case <-stop:timer.Stop();errs<-nil;return;case <-ctx.Done():timer.Stop();errs<-ctx.Err();return;case <-timer.C:}
   select{case <-stop:errs<-nil;return;default:}
   if !allowed(){errs<-errors.New("muted");return}
   if e2=s.w.Write(ctx,websocket.MessageBinary,packet[:z]);e2!=nil{errs<-e2;return}
   opusPackets.Add(1)
   opusBytes.Add(uint64(z))
   next=time.Now().Add(60*time.Millisecond)
   if explicitEnd{
    if done,reason:=detector.accept(pcm);done{
     mark("INPUT_END_"+strings.ToUpper(reason))
     mark(detector.numericSummary())
     errs<-endInput();return
    }
   }
   if e==io.ErrUnexpectedEOF{
    if explicitEnd{mark(detector.numericSummary())}
    errs<-endInput();return
   }
  }
  if explicitEnd{mark(detector.numericSummary())}
  errs<-endInput() // explicitly finish the bounded manual one-turn input
 }()
 dec,e:=opus.NewDecoderWithOutput(48000,1);if e!=nil{return e}
 pcm:=make([]int16,5760); raw:=make([]byte,5760*4)
 heard,tts:=false,false
 samples:=0
 var recognized, firstSentence string
 sentenceCount:=0
 unexpectedEventLogged:=false
 lastBackendKind:="none"
 firstAfterStopLogged:=false
 // A dedicated read goroutine keeps the main loop responsive to sender errors.
 type event struct{k websocket.MessageType;b []byte;e error;received time.Time}
 events:=make(chan event,1)
 readCtx,cancel:=context.WithCancel(ctx);defer cancel()
 readerDone:=make(chan struct{})
 go func(){
  defer close(readerDone)
  for{
   k,b,e:=s.w.Read(readCtx)
   terminal:=e!=nil
   if e==nil&&k==websocket.MessageText{
    var m leonXMessage
    if json.Unmarshal(b,&m)==nil{
     terminal=(m.Type=="tts"&&m.State=="stop")||m.Type=="alert"||m.Type=="goodbye"
    }
   }
   select{case events<-event{k,b,e,time.Now()}:case <-readCtx.Done():return}
   // Do not issue another Read past the turn boundary. Canceling an
   // outstanding websocket Read can close the entire connection.
   if terminal{return}
  }
 }()
 for{
  select{
  case <-ctx.Done():return ctx.Err()
  case <-inputStopped:
   if observe!=nil{if e:=observe("input_end","");e!=nil{return e}}
  case e:=<-errs:
   if e!=nil{return e};errs=nil
  case ev:=<-events:
   // Measure when first inbound frame (or EOF) arrives AFTER stop was
   // written, not merely when the client finished reading its local pipe.
   if at:=stopAtUnixNs.Load();at>0&&!firstAfterStopLogged&&ev.received.UnixNano()>=at{
    mark(fmt.Sprintf("BACKEND_FIRST_AFTER_STOP_MS=%d",(ev.received.UnixNano()-at)/int64(time.Millisecond)))
    mark("BACKEND_FIRST_AFTER_STOP_KIND="+autoDiagnosticEventKind(ev.k,ev.b,ev.e))
    firstAfterStopLogged=true
   }
   if ev.e!=nil{
    mark("BACKEND_LAST_EVENT_KIND="+lastBackendKind)
    if at:=stopAtUnixNs.Load();at>0{
     mark(fmt.Sprintf("BACKEND_EOF_AFTER_STOP_MS=%d",(ev.received.UnixNano()-at)/int64(time.Millisecond)))
    }
    // Do not collapse a network EOF into "no speech". A close without STT
    // can mean many things; report only event presence and numeric close code.
    if !heard&&!tts {
     mark(fmt.Sprintf("BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=%d",websocket.CloseStatus(ev.e)))
    }
    return ev.e
   }
   if !allowed(){return errors.New("muted")}
   if ev.k==websocket.MessageBinary{
    lastBackendKind="audio"
    if !tts||len(ev.b)==0||len(ev.b)>1275{return errors.New("unexpected audio")}
    n,e:=dec.DecodeToInt16(ev.b,pcm)
    if e!=nil||n<1||n>len(pcm){return errors.New("reply decode")}
    if samples+n>autoReplyMax{mark("REPLY_LIMIT");return errors.New("reply duration limit")}
    if samples==0&&explicitEnd{
     mark(fmt.Sprintf("FIRST_PACKET_READ_MS=%d",ev.received.Sub(start).Milliseconds()))
     stamp("FIRST_PACKET_HANDLED")
    }
    for i,v:=range pcm[:n]{
     x:=uint16(int16(int32(v)/4))
     binary.LittleEndian.PutUint16(raw[i*4:],x);binary.LittleEndian.PutUint16(raw[i*4+2:],x)
    }
    written,e:=output(ctx,raw[:n*4]);if e!=nil{return e}
    if e=ctx.Err();e!=nil{return e}
    if written!=n*4{return io.ErrShortWrite}
    if samples==0{
     stamp("FIRST_PCM_WRITTEN") // Pipe write accepted, NOT acoustic playback.
     stamp("FIRST_AUDIO") // Historical marker retained for log compatibility.
    }
    samples+=n
    continue
   }
   var m leonXMessage
   if json.Unmarshal(ev.b,&m)!=nil{return errors.New("event")}
   lastBackendKind=autoDiagnosticMessageKind(m.Type,m.State)
   if !unexpectedEventLogged && m.Type!="stt" && m.Type!="tts" &&
    m.Type!="alert" && m.Type!="goodbye" {
    // Whitelist only protocol event categories; never log untrusted JSON
    // values, recognized text, tool arguments, or full server messages.
    category:="other"
    switch m.Type{
    case "error","system","mcp","listen","hello","llm":category=m.Type
    }
    mark("BACKEND_UNEXPECTED_EVENT_KIND="+category)
    unexpectedEventLogged=true
   }
   if m.Type=="alert"||m.Type=="goodbye"{
    endErr:=autoServerEnd(m.Type,heard,tts,samples)
    halt()
    // A normal closure is not reusable until both protocol loops have
    // stopped. Do not mask an in-flight sender failure or cancellation.
    if errors.Is(endErr,errAutoSessionEnded)&&joinSender{
     select{case <-readerDone:case <-ctx.Done():return ctx.Err()}
     select{case <-senderDone:case <-ctx.Done():return ctx.Err()}
     if e:=ctx.Err();e!=nil{return e}
     if errs!=nil{select{case e:=<-errs:if e!=nil{return e};default:}}
    }
    return endErr
   }
   if m.Type=="stt"&&strings.TrimSpace(m.Text)!=""{
    firstRecognition:=!heard
    if firstRecognition{stamp("STT")};heard=true;recognized=strings.TrimSpace(m.Text);halt()
    if firstRecognition&&observe!=nil{if e:=observe("stt",recognized);e!=nil{return e}}
   }
   if m.Type=="tts"&&m.State=="start"{
    if tts{return errors.New("duplicate tts")}
    tts=true;halt();stamp("TTS_START")
    // For a cancellable source, finish the previous producer before
    // accepting the first output packet. Legacy one-shot stdin cannot
    // promise this handshake and deliberately retains its old behavior.
    if joinSender{
     select{case <-senderDone:case <-ctx.Done():return ctx.Err()}
     if errs!=nil{select{case e:=<-errs:if e!=nil{return e};errs=nil;default:}}
     if !allowed(){return errors.New("muted")}
     if explicitEnd{stamp("SENDER_JOINED")}
    }
    if observe!=nil{if e:=observe("tts_start","");e!=nil{return e}}
    if explicitEnd{stamp("OUTPUT_READY")} // Source released, player spawned.
   }
   // Compare protocol text metadata without exposing speech in logs.
   if m.Type=="tts"&&m.State=="sentence_start"&&strings.TrimSpace(m.Text)!=""{
    if sentenceCount==0{firstSentence=strings.TrimSpace(m.Text)}
    sentenceCount++
   }
   if m.Type=="tts"&&m.State=="stop"{
    halt();stamp("TTS_STOP")
    if !heard||!tts||samples==0{return errors.New("incomplete turn")}
    select{case <-readerDone:case <-ctx.Done():return ctx.Err()}
    if joinSender{
     select{case <-senderDone:case <-ctx.Done():return ctx.Err()}
     if errs!=nil{select{case e:=<-errs:if e!=nil{return e};default:}}
    }
    switch {
    case sentenceCount==0:mark("REPLY_TEXT=absent")
    case sentenceCount>1:mark("REPLY_TEXT=multiple_sentences")
    case strings.EqualFold(strings.TrimRight(firstSentence,".!?"),strings.TrimRight(recognized,".!?")):mark("REPLY_TEXT=matches_stt")
    default:mark("REPLY_TEXT=differs_from_stt")
    }
    mark(fmt.Sprintf("REPLY_PCM_MS=%d",samples*1000/48000))
    return nil
   }
  }
 }
}
// Dialogue sequencing, independently of any audio device or service lifecycle.
// The caller has already received an explicit activation. All callbacks must
// honor context cancellation; awaitSpeech must only report a new utterance.
// drain means actual completion at the playback sink, not TTS stop.
const autoFollowupWindow = 30*time.Second
func autoDialogue(ctx context.Context, limit int, run func(context.Context,int)error, drain func(context.Context,int)error, awaitSpeech func(context.Context)(bool,error))(int,error){
 return autoDialogueWindow(ctx,limit,autoFollowupWindow,run,drain,awaitSpeech)
}
func autoDialogueWindow(ctx context.Context,limit int,window time.Duration,run func(context.Context,int)error,drain func(context.Context,int)error,awaitSpeech func(context.Context)(bool,error))(int,error){
 if limit<1||limit>16||window<=0||window>autoFollowupWindow||run==nil||drain==nil||awaitSpeech==nil{return 0,errors.New("invalid dialogue options")}
 for i:=0;i<limit;i++{
  if e:=ctx.Err();e!=nil{return i,e}
  if e:=run(ctx,i);e!=nil{
   if parentErr:=ctx.Err();parentErr!=nil{return i,parentErr}
   if errors.Is(e,errAutoSessionEnded){return i,nil}
   return i,e
  }
  if e:=drain(ctx,i);e!=nil{return i,e}
  if e:=ctx.Err();e!=nil{return i+1,e}
  if i+1==limit{return i+1,nil}
  // Only the wait for the beginning of the next utterance is timed.
  // The actual new turn receives the parent context, not this short timer.
  wait,cancel:=context.WithTimeout(ctx,window)
  ready,e:=awaitSpeech(wait)
  expired:=wait.Err()
  cancel()
  if parentErr:=ctx.Err();parentErr!=nil{return i+1,parentErr}
  if expired==context.DeadlineExceeded&&(e==nil||errors.Is(e,context.DeadlineExceeded)){return i+1,nil}
  if e!=nil{return i+1,e}
  if expired!=nil{return i+1,expired}
  if !ready{return i+1,nil}
 }
 return limit,nil
}

// Software-only composition of the existing reusable turn and dialogue APIs.
// The caller supplies the source and sink; no hardware or service management.
func autoDialogueIO(ctx context.Context,s *leonXSession,limit int,open func(context.Context,int)(autoPCMRead,autoPCMWrite,error),drain func(context.Context,int)error,awaitSpeech func(context.Context)(bool,error),allowed func()bool,mark func(string))(int,error){
 if s==nil||open==nil||allowed==nil||mark==nil{return 0,errors.New("invalid dialogue IO")}
 return autoDialogue(ctx,limit,func(ctx context.Context,i int)error{
  read,write,e:=open(ctx,i)
  if e!=nil{return e}
  if read==nil||write==nil{return errors.New("missing dialogue IO")}
  return autoTurnWithIO(ctx,s,read,write,allowed,mark)
 },drain,awaitSpeech)
}

// Explicit source acknowledgement for caller-supplied audio interfaces.
// read cancellation only ends the transport sender. release must confirm
// that the caller's source has actually finished this turn before output.
// No process, device or service management is performed here.
func autoTurnWithAcknowledgedIO(ctx context.Context,s *leonXSession,read autoPCMRead,write autoPCMWrite,release func(context.Context)error,allowed func()bool,mark func(string))error{
 return autoTurnWithSeparatePlayerStart(ctx,s,read,write,release,nil,allowed,mark)
}
// The actual Mini2 owner uses this separation: listen.stop may release
// the microphone BEFORE cloud TTS, but the ALSA reply player is launched
// ONLY at tts.start. The prior generic callback API remains compatible.
func autoTurnWithSeparatePlayerStart(ctx context.Context,s *leonXSession,read autoPCMRead,write autoPCMWrite,release func(context.Context)error,startPlayer func(context.Context)error,allowed func()bool,mark func(string))error{
 if s==nil||read==nil||write==nil||release==nil||allowed==nil||mark==nil{return errors.New("invalid acknowledged IO")}
 // Either TTS begins first, or our own explicit listen.stop was sent.
 // Both endpoints must release exactly once, with the same source ACK guard.
 // This fixes first-turn capture queue overflow if server TTS is delayed
 // after our 7.2s no-speech manual stop. No cloud protocol changes.
 var releaseOnce sync.Once
 var releaseErr error
 return autoTurnCoreEventsMode(ctx,s,read,write,allowed,mark,true,func(kind,_ string)error{
  if kind!="tts_start"&&kind!="input_end"{return nil}
  releaseOnce.Do(func(){
   releaseErr=func()error{
    if e:=ctx.Err();e!=nil{return e}
    if !allowed(){return errors.New("muted")}
    if kind=="input_end"{mark("SOURCE_RELEASE_TRIGGER_INPUT_END")}else{mark("SOURCE_RELEASE_TRIGGER_TTS_START")}
    if e:=release(ctx);e!=nil{return e}
    if e:=ctx.Err();e!=nil{return e}
    if !allowed(){return errors.New("muted")}
    mark("SOURCE_RELEASE_ACK")
    return nil
   }()
  })
  if releaseErr!=nil{return releaseErr}
  // Opening the playback sink early could claim ALSA while the backend is
  // still processing. Do not start it on listen.stop; only on actual TTS.
  if kind=="tts_start"&&startPlayer!=nil{
   if e:=ctx.Err();e!=nil{return e}
   if !allowed(){return errors.New("muted")}
   return startPlayer(ctx)
  }
  return nil
 },true)
}

// The caller supplies an already authorized source and sink for each turn,
// their source-completion acknowledgement and actual sink drain.
// No hardware assumptions, child processes or service lifecycle.
type autoAcknowledgedIO struct{
 read autoPCMRead
 write autoPCMWrite
 release func(context.Context)error
}
// The existing pcm-output utility reports the number of frames only after
// successful ALSA drain and close. A receipt must be paired with a clean
// sink result by its caller. Neither a TTS stop nor a partial count suffices.
func autoVerifyPlaybackDrain(receipt string,pcmBytes int)error{
 if pcmBytes<=0||pcmBytes%4!=0||pcmBytes>autoReplyMax*4{return errors.New("invalid playback PCM count")}
 expected:=fmt.Sprintf("PCM_PLAYBACK_DRAINED_FRAMES=%d",pcmBytes/4)
 if strings.TrimSuffix(receipt,"\n")!=expected{return errors.New("playback drain receipt mismatch")}
 return nil
}

// drain returns the existing player's receipt only after successful
// completion; its error must include any failed sink exit. This API never
// launches a player or grants access to hardware.
func autoDialogueAcknowledgedIO(ctx context.Context,s *leonXSession,limit int,open func(context.Context,int)(autoAcknowledgedIO,error),drain func(context.Context,int)(string,error),awaitSpeech func(context.Context)(bool,error),allowed func()bool,mark func(string))(int,error){
 if s==nil||open==nil||drain==nil||allowed==nil||mark==nil{return 0,errors.New("invalid acknowledged dialogue IO")}
 pcmBytes:=0
 return autoDialogue(ctx,limit,func(c context.Context,i int)error{
  if !allowed(){return errors.New("muted")}
  turn,e:=open(c,i);if e!=nil{return e}
  if turn.read==nil||turn.write==nil||turn.release==nil{return errors.New("missing acknowledged turn IO")}
  pcmBytes=0
  return autoTurnWithAcknowledgedIO(c,s,turn.read,func(c context.Context,b []byte)(int,error){
   n,e:=turn.write(c,b)
   if e==nil&&n==len(b){pcmBytes+=n}
   return n,e
  },turn.release,allowed,mark)
 },func(c context.Context,i int)error{
  if !allowed(){return errors.New("muted")}
  receipt,e:=drain(c,i);if e!=nil{return e}
  if e=c.Err();e!=nil{return e}
  if !allowed(){return errors.New("muted")}
  if e=autoVerifyPlaybackDrain(receipt,pcmBytes);e!=nil{return e}
  mark("PLAYBACK_DRAIN_ACK")
  return nil
 },awaitSpeech)
}

// Close both reader handles, after the sender has stopped, to release the
// one-turn producer's pipe. This is not an acknowledgement of hardware stop.
func autoCloseTurnInput(input, inherited io.Closer) error {
 closeOne:=func(c io.Closer)error{e:=c.Close();if errors.Is(e,os.ErrClosed){return nil};return e}
 return errors.Join(closeOne(input),closeOne(inherited))
}

// The matching Rust source emits this receipt only after its local capture
// and writer futures complete. The caller supplies already authorized pipes.
// No process creation, privilege change or service lifecycle is implemented.
const autoSourceReceipt="JACOB_SOURCE_RELEASED_V1\n"
func autoRequestSourceRelease(ctx context.Context,control,receipt *os.File)error{
 c,cancel:=context.WithTimeout(ctx,3*time.Second);defer cancel()
 if e:=c.Err();e!=nil{return e}
 deadline,_:=c.Deadline()
 if e:=control.SetWriteDeadline(deadline);e!=nil{return e}
 n,e:=control.Write([]byte{'S'})
 if e!=nil{return e};if n!=1{return io.ErrShortWrite}
 b:=make([]byte,len(autoSourceReceipt))
 if _,e=autoPipeReadFull(c,receipt,b);e!=nil{return e}
 if string(b)!=autoSourceReceipt{return errors.New("source receipt mismatch")}
 // Reject extra bytes; require the source's receipt pipe to be closed.
 var tail [1]byte
 n,e=autoPipeReadFull(c,receipt,tail[:])
 if n!=0||e!=io.EOF{return errors.New("source receipt not finalized")}
 return c.Err()
}
func autoOpenHandshakePipe(path string,flags int)(*os.File,error){
 info,e:=os.Stat(path);if e!=nil{return nil,e}
 if info.Mode()&os.ModeNamedPipe==0{return nil,errors.New("expected handshake pipe")}
 return os.OpenFile(path,flags,0)
}

func runAuto()error{
 if len(os.Args)!=2||!autoUnmuted(){return errors.New("explicit optin or mute")}
 acknowledged:=os.Args[1]=="--auto-one-turn-ack"
 if !acknowledged&&os.Args[1]!="--auto-one-turn"{return errors.New("explicit optin required")}
 var control,receipt *os.File
 if acknowledged{
  var e error
  control,e=autoOpenHandshakePipe("/proc/self/fd/3",os.O_WRONLY);if e!=nil{return e};defer control.Close()
  receipt,e=autoOpenHandshakePipe("/proc/self/fd/4",os.O_RDONLY);if e!=nil{return e};defer receipt.Close()
  if e=control.SetWriteDeadline(time.Time{});e!=nil{return e}
  if e=receipt.SetReadDeadline(time.Time{});e!=nil{return e}
 }
 // No connection before first activated PCM arrives. Reopen an inherited
 // Linux pipe as a Go-managed pollable file; reject other input kinds.
 info,e:=os.Stdin.Stat();if e!=nil{return e}
 if info.Mode()&os.ModeNamedPipe==0{return errors.New("expected PCM pipe")}
 input,e:=os.Open("/proc/self/fd/0");if e!=nil{return e};defer input.Close()
 if e=input.SetReadDeadline(time.Time{});e!=nil{return e}
 firstCtx,firstCancel:=context.WithTimeout(context.Background(),45*time.Second)
 first:=make([]byte,1920)
 _,e=autoPipeReadFull(firstCtx,input,first);firstCancel()
 if e!=nil{return e}
 if !autoUnmuted(){return errors.New("muted")}
 c,e:=leonXLoad();if e!=nil{return e}
 ctx,cancel:=context.WithTimeout(context.Background(),100*time.Second);defer cancel()
 defer os.Stdin.Close()
 go func(){tick:=time.NewTicker(50*time.Millisecond);defer tick.Stop();for{select{
 case <-ctx.Done():return
 case <-tick.C:if !autoUnmuted(){cancel();return}
 }}}()
 t:=time.Now()
 s,e:=leonXOpenSession(ctx,c);if e!=nil{return e};defer s.Close()
 fmt.Fprintf(os.Stderr,"JACOB_AUTO_HELLO_MS=%d\n",time.Since(t).Milliseconds())
 firstPending:=true
 read:=func(readCtx context.Context,b []byte)(int,error){
  if e:=readCtx.Err();e!=nil{return 0,e}
  if firstPending{
   firstPending=false
   if len(b)!=len(first){return 0,errors.New("unexpected PCM block size")}
   return copy(b,first),nil
  }
  return autoPipeReadFull(readCtx,input,b)
 }
 mark:=func(k string){fmt.Fprintln(os.Stderr,"JACOB_AUTO_"+k)}
 if acknowledged{
  e=autoTurnWithAcknowledgedIO(ctx,s,read,autoLegacyWriter(os.Stdout),func(c context.Context)error{
   if e:=autoRequestSourceRelease(c,control,receipt);e!=nil{return e}
   return autoCloseTurnInput(input,os.Stdin)
  },autoUnmuted,mark)
 }else{
 e=autoTurnCoreEvents(ctx,s,read,autoLegacyWriter(os.Stdout),autoUnmuted,mark,true,func(kind,_ string)error{
  // autoTurnCoreEvents calls this after senderDone at TTS start.
  if kind!="tts_start"{return nil}
  if e:=autoCloseTurnInput(input,os.Stdin);e!=nil{return e}
  fmt.Fprintln(os.Stderr,"JACOB_AUTO_INPUT_PIPE_RELEASED")
  return nil
 })
 }
 if e!=nil{return e}
 fmt.Fprintln(os.Stderr,"JACOB_AUTO_ON_DEVICE_TURN=complete")
 return nil
}
func main(){
 var err error
 if len(os.Args)>=2&&os.Args[1]=="--auto-device-dialogue"{
  err=runDeviceDialogue()
 }else{
  err=runAuto()
 }
 if err!=nil{
  fmt.Fprintln(os.Stderr,"JACOB_AUTO_CONNECTOR_ERROR:",err)
  os.Exit(1)
 }
}
