// Package policy is the hardware-independent R5 conversation lifecycle.
// It implements the exact 30s absolute speech-onset deadline from playback
// drain while explicitly leaving real XiaoZhi/ALSA ownership to the adapter.
// The R4diag binaries, thresholds and launcher are NOT modified.
package policy

import (
 "context"
 "errors"
 "fmt"
 "time"
)

const (
 FirstWakeDeadline=45*time.Second
 FollowupIdleWindow=30*time.Second
 MaxTurnsPerSession=16
)

// 🩵 R5-SOFT-01: 16 is a local product budget, not the XiaoZhi cloud limit.
// 🩵 R5-SOFT-02: 30s starts at ACTUAL verified playback drain, not OpenCapture.
// Capture's "onset" must have independent positive tests for very quiet speech.
// A deterministic first PCM byte from no-gate R4 is NOT such an onset.
type Capture interface {
 AwaitOnset(ctx context.Context)(bool,error)
 ReleaseWithAck(ctx context.Context)error
 Close()error
}
type Reply interface{}
type Session interface {
 OpenCapture(ctx context.Context,followup bool)(Capture,error)
 CloudTurn(ctx context.Context,capture Capture,turn int)(Reply,error)
 PlayReply(ctx context.Context,reply Reply,turn int)error
 PlaybackDrained(ctx context.Context,turn int)error
 Close()error
}
type Opener func(context.Context)(Session,error)
var ErrFirstWake=errors.New("R5_FIRST_WAKE_NOT_DETECTED")
var ErrUnconfirmedSource=errors.New("R5_HARD_SOURCE_NOT_RELEASED")
var ErrUnconfirmedDrain=errors.New("R5_HARD_PLAYBACK_NOT_DRAINED")

func Run(ctx context.Context, open Opener, maxTurns int)(completed int,err error){
 return run(ctx,open,maxTurns,FirstWakeDeadline,FollowupIdleWindow,time.Now)
}
func run(ctx context.Context,open Opener,maxTurns int,firstWait,idleWait time.Duration,clock func()time.Time)(completed int,err error){
 if maxTurns<1||maxTurns>MaxTurnsPerSession{
  return 0,fmt.Errorf("R5_SOFT_MAX_TURNS_INVALID actual=%d expected=1..16",maxTurns)
 }
 if open==nil||clock==nil{return 0,errors.New("R5_HARD_SESSION_OWNER_MISSING")}
 if firstWait<=0||idleWait<=0||idleWait>FollowupIdleWindow{
  return 0,errors.New("R5_SOFT_DEADLINE_CONFIGURATION_INVALID")
 }
 if e:=ctx.Err();e!=nil{return 0,e}
 sess,e:=open(ctx)
 if e!=nil{return 0,e}
 if sess==nil{return 0,errors.New("R5_HARD_SESSION_OPEN_RETURNED_NIL")}
 defer func(){err=errors.Join(err,sess.Close())}()
 var previousDrain time.Time
 for turn:=0;turn<maxTurns;turn++{
  if e=ctx.Err();e!=nil{return completed,e}
  followup:=turn!=0
  deadline:=clock().Add(firstWait)
  if followup{
    if previousDrain.IsZero(){return completed,errors.New("R5_HARD_PREVIOUS_DRAIN_MISSING")}
    deadline=previousDrain.Add(idleWait)
  }
  // An absolute deadline BEFORE OpenCapture correctly includes microphone
  // preparation latency. It limits onset only, NOT full utterance or TTS.
  waitCtx,stopWait:=context.WithDeadline(ctx,deadline)
  if waitCtx.Err()!=nil{
    stopWait()
    if e=ctx.Err();e!=nil{return completed,e}
    if followup{return completed,nil}
    return completed,ErrFirstWake
  }
  cap,e:=sess.OpenCapture(waitCtx,followup)
  if e!=nil{
    timedout:=waitCtx.Err()==context.DeadlineExceeded
    stopWait()
    if ctx.Err()!=nil{return completed,ctx.Err()}
    if followup&&timedout&&(errors.Is(e,context.DeadlineExceeded)||errors.Is(e,context.Canceled)){return completed,nil}
    return completed,fmt.Errorf("R5_CAPTURE_OPEN turn=%d: %w",turn+1,e)
  }
  if cap==nil{stopWait();return completed,errors.New("R5_HARD_CAPTURE_NIL")}
  complete,idle,e:=func()(done bool,idle bool,turnErr error){
   defer func(){turnErr=errors.Join(turnErr,cap.Close())}()
   started,waitErr:=cap.AwaitOnset(waitCtx)
   waitExceeded:=waitCtx.Err()==context.DeadlineExceeded
   stopWait()
   if e:=ctx.Err();e!=nil{return false,false,e}
   if followup&&waitExceeded&&!started&&
      (waitErr==nil||errors.Is(waitErr,context.DeadlineExceeded)||errors.Is(waitErr,context.Canceled)){
     return false,true,nil
   }
   if waitErr!=nil{return false,false,fmt.Errorf("R5_ONSET_WAIT turn=%d: %w",turn+1,waitErr)}
   if !started{
    if followup{return false,true,nil}
    return false,false,ErrFirstWake
   }
   // The idle deadline is now gone; use PARENT ctx for full question+reply.
   reply,e:=sess.CloudTurn(ctx,cap,turn+1)
   if e!=nil{return false,false,fmt.Errorf("R5_CLOUD_TURN turn=%d: %w",turn+1,e)}
   if e=cap.ReleaseWithAck(ctx);e!=nil{
    return false,false,fmt.Errorf("%w turn=%d: %v",ErrUnconfirmedSource,turn+1,e)
   }
   if e=sess.PlayReply(ctx,reply,turn+1);e!=nil{
    return false,false,fmt.Errorf("R5_PLAY_REPLY turn=%d: %w",turn+1,e)
   }
   if e=sess.PlaybackDrained(ctx,turn+1);e!=nil{
    return false,false,fmt.Errorf("%w turn=%d: %v",ErrUnconfirmedDrain,turn+1,e)
   }
   previousDrain=clock()
   return true,false,nil
  }()
  if e!=nil{return completed,e}
  if idle{break}
  if !complete{return completed,errors.New("R5_HARD_UNFINISHED_TURN")}
  completed++
 }
 return completed,nil
}
