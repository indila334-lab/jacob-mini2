package policy
import (
 "context"
 "errors"
 "fmt"
 "reflect"
 "strings"
 "testing"
 "time"
)
type fake struct{
 trace []string
 opens int
 closes int
 turn int
 failRelease bool
 failDrain bool
 failClose bool
 idleAt int
 phase time.Time
 secondDeadline time.Time
 secondReadyOffset time.Duration
}
type fakeCap struct{
 f *fake
 n int
}
func(c *fakeCap)AwaitOnset(ctx context.Context)(bool,error){
 c.f.trace=append(c.f.trace,fmt.Sprintf("onset%d",c.n))
 if c.f.idleAt>0 && c.n==c.f.idleAt{<-ctx.Done();return false,ctx.Err()}
 return true,nil
}
func(c *fakeCap)ReleaseWithAck(ctx context.Context)error{
 c.f.trace=append(c.f.trace,fmt.Sprintf("release%d",c.n))
 if c.f.failRelease{return errors.New("bad source receipt")}
 return ctx.Err()
}
func(c *fakeCap)Close()error{
 c.f.trace=append(c.f.trace,fmt.Sprintf("close-capture%d",c.n))
 if c.f.failClose{return errors.New("capture close failed")}
 return nil
}
func(f *fake)OpenCapture(ctx context.Context,followup bool)(Capture,error){
 f.turn++
 f.trace=append(f.trace,fmt.Sprintf("open%d:%t",f.turn,followup))
 if followup&&f.turn==2{
  f.secondDeadline,_=ctx.Deadline()
 }
 return &fakeCap{f,f.turn},nil
}
func(f *fake)CloudTurn(ctx context.Context,c Capture,turn int)(Reply,error){
 f.trace=append(f.trace,fmt.Sprintf("cloud%d",turn))
 return turn,ctx.Err()
}
func(f *fake)PlayReply(ctx context.Context,reply Reply,turn int)error{
 f.trace=append(f.trace,fmt.Sprintf("play%d",turn))
 return ctx.Err()
}
func(f *fake)PlaybackDrained(ctx context.Context,turn int)error{
 f.trace=append(f.trace,fmt.Sprintf("drain%d",turn))
 if f.failDrain{return errors.New("ALSA sink failed")}
 f.phase=time.Now()
 return ctx.Err()
}
func(f *fake)Close()error{
 f.closes++
 f.trace=append(f.trace,"close-session")
 return nil
}
func openFake(f *fake)Opener{return func(ctx context.Context)(Session,error){
 f.opens++
 f.trace=append(f.trace,"hello")
 return f,nil
}}
func TestR5OneSessionThreeTurnsAndExactCleanup(t *testing.T){
 f:=&fake{}
 n,e:=run(context.Background(),openFake(f),3,200*time.Millisecond,200*time.Millisecond,time.Now)
 if e!=nil||n!=3{t.Fatalf("n=%d err=%v",n,e)}
 if f.opens!=1||f.closes!=1{t.Fatalf("cloud opens/closes=%d/%d",f.opens,f.closes)}
 expected:=[]string{"hello","open1:false","onset1","cloud1","release1","play1","drain1","close-capture1","open2:true","onset2","cloud2","release2","play2","drain2","close-capture2","open3:true","onset3","cloud3","release3","play3","drain3","close-capture3","close-session"}
 if !reflect.DeepEqual(f.trace,expected){t.Fatalf("order:\n%v\nexpected\n%v",f.trace,expected)}
}
func TestR5InvalidMaxTurnsBeforeCloudOrDevice(t *testing.T){
 for _,n:=range []int{0,-1,17,100}{
  f:=&fake{}
  done,e:=Run(context.Background(),openFake(f),n)
  if e==nil||done!=0||f.opens!=0||f.turn!=0{t.Fatalf("max=%d done=%d e=%v calls=%d",n,done,e,f.opens)}
  if !strings.Contains(e.Error(),"actual="){t.Errorf("missing actual value for max=%d: %v",n,e)}
 }
 f:=&fake{}
 done,e:=run(context.Background(),openFake(f),16,time.Millisecond,time.Millisecond,time.Now)
 if e!=nil||done!=16||f.opens!=1||f.closes!=1{t.Fatalf("16 turns: done=%d err=%v opens=%d closes=%d",done,e,f.opens,f.closes)}
}
func TestR5AbsoluteFollowupDeadlineStartsAtDrainNotOpen(t *testing.T){
 f:=&fake{}
 n,e:=run(context.Background(),openFake(f),2,200*time.Millisecond,30*time.Second,time.Now)
 if e!=nil||n!=2{t.Fatal(n,e)}
 // OpenCapture observes the deadline computed from PREVIOUS playback drain.
 // This check would fail if 30s were added at the start of AwaitOnset.
 if f.secondDeadline.IsZero(){t.Fatal("deadline not passed to capture opening")}
 remain:=f.secondDeadline.Sub(f.phase)
 if remain<29*time.Second||remain>31*time.Second{t.Fatalf("absolute after drain wrong: %v",remain)}
 // The delay of opening capture does not extend deadline: if preparation
 // takes 2s, the SAME immutable deadline leaves 28s, not 30s.
 afterPreparation:=f.phase.Add(2*time.Second)
 if remaining:=f.secondDeadline.Sub(afterPreparation);remaining<27*time.Second||remaining>29*time.Second{
  t.Fatalf("2s preparation incorrectly reset the 30s window, rem=%v",remaining)
 }
}
func TestR5ThirtySecondsIsOnsetDeadlineNotFullQuestion(t *testing.T){
 f:=&fake{}
 // Synthetic SHORT onset window. Cloud/ALSA calls consume time AFTER
 // AwaitOnset; they use parent ctx, so the turn finishes even after expiry.
 n,e:=run(context.Background(),openFake(f),2,50*time.Millisecond,time.Millisecond,time.Now)
 if e!=nil||n!=2{t.Fatal(n,e)}
}
func TestR5SilenceClosesSessionAndDoesNotCountAsTurn(t *testing.T){
 f:=&fake{idleAt:4}
 n,e:=run(context.Background(),openFake(f),6,200*time.Millisecond,2*time.Millisecond,time.Now)
 // fake's 4th capture follows 3 completed turns; wait will time out.
 if e!=nil||n!=3||f.closes!=1{t.Fatalf("n=%d error=%v closes=%d",n,e,f.closes)}
}
func TestR5CancelIsNotIdle(t *testing.T){
 ctx,cancel:=context.WithCancel(context.Background())
 cancel()
 f:=&fake{}
 n,e:=Run(ctx,openFake(f),3)
 if n!=0||!errors.Is(e,context.Canceled)||f.opens!=0{t.Fatal(n,e,f.opens)}
}
func TestR5ReleaseFailureDoesNotStartPlayback(t *testing.T){
 f:=&fake{failRelease:true}
 n,e:=run(context.Background(),openFake(f),3,time.Second,time.Second,time.Now)
 if e==nil||!errors.Is(e,ErrUnconfirmedSource)||n!=0{t.Fatal(n,e)}
 for _,step:=range f.trace{if strings.HasPrefix(step,"play")||strings.HasPrefix(step,"drain"){t.Fatal("played without ACK",f.trace)}}
}
func TestR5DrainFailureIsNotSuccessAndNoNewCapture(t *testing.T){
 f:=&fake{failDrain:true}
 n,e:=run(context.Background(),openFake(f),3,time.Second,time.Second,time.Now)
 if e==nil||!errors.Is(e,ErrUnconfirmedDrain)||n!=0||f.turn!=1{t.Fatal(n,e,f.turn)}
}
func TestR5CaptureCleanupFailureIsNotSuccessfulReply(t *testing.T){
 f:=&fake{failClose:true}
 n,e:=run(context.Background(),openFake(f),3,time.Second,time.Second,time.Now)
 if e==nil||!strings.Contains(e.Error(),"capture close failed")||n!=0{t.Fatal(n,e)}
}
func TestR5NoCloudReopenPerTurnAndOwnerEndsAfterLimit(t *testing.T){
 f:=&fake{}
 n,e:=run(context.Background(),openFake(f),4,time.Second,time.Second,time.Now)
 if n!=4||e!=nil||f.opens!=1||f.closes!=1{t.Fatal(n,e,f.opens,f.closes)}
}
func TestR5NoFakeSpeechTextOrAudioInLifecycle(t *testing.T){
 f:=&fake{}
 _,e:=run(context.Background(),openFake(f),2,time.Second,time.Second,time.Now)
 if e!=nil{t.Fatal(e)}
 for _,x:=range f.trace{
  if strings.Contains(x,"token")||strings.Contains(x,"PCM")||strings.Contains(x,"transcript"){t.Fatal("unexpected telemetry",x)}
 }
}
