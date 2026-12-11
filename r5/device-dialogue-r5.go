package main

// R5 ISOLATED: based byte-for-byte on the R4diag device supervisor that
// physically completed 2 turns 2026-12-11. It never manages stock services.
// This file is compiled ONLY in a new R5 workspace, never over the R4 source.
// Source is released BEFORE the reply player opens ALSA. After verified
// player drain, next capture starts WITHOUT the first-turn wake word.
// One XiaoZhi websocket/session remains open for all configured 1..16 turns.
import (
    "context"
    "errors"
    "fmt"
    "io"
    "os"
    "os/exec"
    "strconv"
    "path/filepath"
    "strings"
    "time"
)

const deviceDialogueMaxTurns=16
const deviceFollowupWait=37*time.Second
// First wake is still 45s in source.awaitFirst; the 30s post-drain speech
// onset UX budget is NOT YET established by the proven no-gate R4 capture.
// Do not claim real 30s idle handling before an onset detector is proven.
func r5TurnCount(raw string)(int,error){
    n,e:=strconv.Atoi(raw)
    if e!=nil||n<1||n>deviceDialogueMaxTurns{
        return 0,fmt.Errorf("R5_SOFT_MAX_TURNS_INVALID actual=%q expected=1..16",raw)
    }
    return n,nil
}
func r5TurnBudget(turns int)(time.Duration,error){
    if turns<1||turns>deviceDialogueMaxTurns{
        return 0,errors.New("R5_SOFT_TURN_BUDGET_INVALID expected=1..16")
    }
    // Per-turn ceiling is independent of the old R4 two-turn 160s cap.
    return (time.Duration(turns)*125+50)*time.Second,nil
}

func deviceExecutable(dir,name string)(string,error){
    if dir=="" || !filepath.IsAbs(dir) || filepath.Clean(dir)!=dir || strings.Contains(name,"/"){return "",errors.New("bad binary path")}
    path:=filepath.Join(dir,name)
    st,e:=os.Lstat(path)
    if e!=nil{return "",e}
    if !st.Mode().IsRegular()||st.Mode().Perm()&0111==0{return "",errors.New("invalid or non-executable device component")}
    return path,nil
}

type deviceSource struct{
    cmd *exec.Cmd
    input,stop,receipt *os.File
    waited bool
}
func (s *deviceSource) closePipes(){
    for _,p:=range []*os.File{s.input,s.stop,s.receipt}{if p!=nil{_ = p.Close()}}
    s.input=nil;s.stop=nil;s.receipt=nil
}
func (s *deviceSource) wait()error{
    if s.waited{return nil}
    s.waited=true
    return s.cmd.Wait()
}
func (s *deviceSource) abort(){
    if s==nil{return}
    s.closePipes()
    if !s.waited{
        if s.cmd.Process!=nil{_ = s.cmd.Process.Kill()}
        _ = s.wait()
    }
}
// Keep baseline R4 unit-test contract without touching any R4 source.
func deviceSourceStart(ctx context.Context,path string,followup bool)(*deviceSource,error){
    return deviceSourceStartR5(ctx,path,followup,0,"")
}
func deviceSourceStartR5(ctx context.Context,path string,followup bool,turn int,binDir string)(*deviceSource,error){
    pcmR,pcmW,e:=os.Pipe();if e!=nil{return nil,e}
    stopR,stopW,e:=os.Pipe();if e!=nil{pcmR.Close();pcmW.Close();return nil,e}
    receiptR,receiptW,e:=os.Pipe();if e!=nil{pcmR.Close();pcmW.Close();stopR.Close();stopW.Close();return nil,e}
    mode:="--stream-one-turn-ack"
    if followup{mode="--stream-followup-ack"}
    cmd:=exec.CommandContext(ctx,path,mode)
    cmd.Stdin=stopR
    cmd.Stdout=pcmW
    // Rust readiness goes through an independent marker, not controller.log.
    // The observer ALWAYS acknowledges stderr bytes, even if logging fails.
    cmd.Stderr=newR5ReadyObserver(os.Stderr,binDir,turn,followup)
    cmd.ExtraFiles=[]*os.File{receiptW}
    e=cmd.Start()
    pcmW.Close();stopR.Close();receiptW.Close()
    if e!=nil{pcmR.Close();stopW.Close();receiptR.Close();return nil,e}
    return &deviceSource{cmd:cmd,input:pcmR,stop:stopW,receipt:receiptR},nil
}
func(s *deviceSource) awaitFirst(ctx context.Context,followup bool)([]byte,bool,error){
    budget:=45*time.Second
    if followup{budget=deviceFollowupWait}
    c,cancel:=context.WithTimeout(ctx,budget);defer cancel()
    block:=make([]byte,1920)
    _,e:=autoPipeReadFull(c,s.input,block)
    if e==nil{return block,false,nil}
    if followup && (errors.Is(e,io.EOF)||errors.Is(e,io.ErrUnexpectedEOF)){
        waitErr:=s.wait()
        var exit *exec.ExitError
        if errors.As(waitErr,&exit)&&exit.ExitCode()==3 {
            s.closePipes()
            return nil,true,nil
        }
        if waitErr!=nil{return nil,false,fmt.Errorf("followup source stopped: %w",waitErr)}
    }
    return nil,false,fmt.Errorf("first PCM block: %w",e)
}
func(s *deviceSource) release(ctx context.Context)error{
    if s==nil||s.input==nil||s.stop==nil||s.receipt==nil{return errors.New("source not armed")}
    ackErr:=autoRequestSourceRelease(ctx,s.stop,s.receipt)
    s.closePipes()
    waitErr:=s.wait()
    return errors.Join(ackErr,waitErr)
}

type devicePlayer struct{
    cmd *exec.Cmd
    input,receipt *os.File
    bytes int
    waited bool
}
func devicePlayerStart(ctx context.Context,path string)(*devicePlayer,error){
    inR,inW,e:=os.Pipe();if e!=nil{return nil,e}
    rcR,rcW,e:=os.Pipe();if e!=nil{inR.Close();inW.Close();return nil,e}
    cmd:=exec.CommandContext(ctx,path,"--play-stdin","default")
    cmd.Stdin=inR
    cmd.Stdout=rcW
    cmd.Stderr=os.Stderr
    e=cmd.Start()
    inR.Close();rcW.Close()
    if e!=nil{inW.Close();rcR.Close();return nil,e}
    return &devicePlayer{cmd:cmd,input:inW,receipt:rcR},nil
}
func(p *devicePlayer) write(ctx context.Context,b []byte)(int,error){
    if p==nil||p.input==nil{return 0,errors.New("player not started after source release")}
    if e:=ctx.Err();e!=nil{return 0,e}
    if e:=p.input.SetWriteDeadline(time.Now().Add(5*time.Second));e!=nil{return 0,e}
    n,e:=p.input.Write(b)
    if e==nil&&n==len(b){p.bytes+=n}
    return n,e
}
func(p *devicePlayer) drain(ctx context.Context)error{
    if p==nil||p.input==nil{return errors.New("no player to drain")}
    e:=p.input.Close();p.input=nil
    if e!=nil{return e}
    // Small trusted receipt emitted only after actual ALSA drain and close.
    // Wait cannot hang past parent ctx: CommandContext kills the owned child.
    waitErr:=p.cmd.Wait();p.waited=true
    b,readErr:=io.ReadAll(io.LimitReader(p.receipt,128))
    _=p.receipt.Close();p.receipt=nil
    if waitErr!=nil{return waitErr}
    if readErr!=nil{return readErr}
    if e=ctx.Err();e!=nil{return e}
    return autoVerifyPlaybackDrain(string(b),p.bytes)
}
func(p *devicePlayer) abort(){
    if p==nil{return}
    if p.input!=nil{_ = p.input.Close();p.input=nil}
    if p.receipt!=nil{_ = p.receipt.Close();p.receipt=nil}
    if !p.waited{
        if p.cmd.Process!=nil{_ = p.cmd.Process.Kill()}
        _ = p.cmd.Wait()
        p.waited=true
    }
}

// runDeviceDialogue is called ONLY after the external guarded owner has
// validated stock state, stopped stock quasar, and verified microphone state.
// Its env opt-in prevents accidental direct launch on the owner phone.
func runDeviceDialogueR5()error{
    if len(os.Args)!=3||os.Args[1]!="--auto-device-dialogue"||os.Getenv("JACOB_DIALOGUE_OPTIN")!="yes_r5_multiturn"{
        return errors.New("R5_HARD_EXPLICIT_OPTIN_REQUIRED expected=yes_r5_multiturn")
    }
    count,e:=r5TurnCount(os.Getenv("JACOB_R5_MAX_TURNS"))
    if e!=nil{return e}
    budget,e:=r5TurnBudget(count)
    if e!=nil{return e}
    fmt.Fprintf(os.Stderr,"JACOB_R5_MAX_TURNS=%d\n",count)
    fmt.Fprintf(os.Stderr,"JACOB_R5_PARENT_BUDGET_SECONDS=%d\n",int(budget.Seconds()))
    if !autoUnmuted(){return errors.New("mic muted")}
    dir:=os.Args[2]
    first,e:=deviceExecutable(dir,"jacob_stream_capture");if e!=nil{return e}
    followup,e:=deviceExecutable(dir,"jacob_followup_capture");if e!=nil{return e}
    playerBin,e:=deviceExecutable(dir,"pcm-output-armhf");if e!=nil{return e}
    cfg,e:=leonXLoad();if e!=nil{return e}
    ctx,cancel:=context.WithTimeout(context.Background(),budget);defer cancel()
    var session *leonXSession
    defer func(){if session!=nil{session.Close()}}()
    mark:=func(s string){fmt.Fprintln(os.Stderr,"JACOB_DIALOGUE_"+s)}
    finished:=0
    for i:=0;i<count;i++{
        if e=ctx.Err();e!=nil{return e}
        if !autoUnmuted(){return errors.New("mic muted before turn")}
        fmt.Fprintf(os.Stderr,"JACOB_DIALOGUE_TURN=%d\n",i+1)
        sourcePath:=first
        if i!=0{sourcePath=followup}
        source,e:=deviceSourceStartR5(ctx,sourcePath,i!=0,i+1,dir)
        if e!=nil{return e}
        var player *devicePlayer
        // Every turn must clean up its own owned children even if cloud fails.
        turnErr:=func()error{
            defer source.abort()
            defer func(){if player!=nil{player.abort()}}()
            block,idle,e:=source.awaitFirst(ctx,i!=0)
            if idle {mark("FOLLOWUP_IDLE");return errAutoSessionEnded}
            if e!=nil{return e}
            if !autoUnmuted(){return errors.New("mic muted before cloud")}
            if session==nil{
                t:=time.Now()
                session,e=leonXOpenSession(ctx,cfg)
                if e!=nil{return e}
                fmt.Fprintf(os.Stderr,"JACOB_DIALOGUE_HELLO_MS=%d\n",time.Since(t).Milliseconds())
                fmt.Fprintln(os.Stderr,"JACOB_R5_SESSION_OPEN_COUNT=1")
            }
            firstPending:=true
            read:=func(c context.Context,b []byte)(int,error){
                if firstPending{
                    firstPending=false
                    if len(b)!=len(block){return 0,errors.New("unexpected PCM block size")}
                    return copy(b,block),nil
                }
                return autoPipeReadFull(c,source.input,b)
            }
            allowed:=func()bool{return ctx.Err()==nil&&autoUnmuted()}
            e=autoTurnWithSeparatePlayerStart(ctx,session,read,
                func(c context.Context,b []byte)(int,error){return player.write(c,b)},
                func(c context.Context)error{
                    started:=time.Now()
                    mark("SOURCE_RELEASE_BEGIN")
                    if e:=source.release(c);e!=nil{return e}
                    mark(fmt.Sprintf("SOURCE_RELEASE_DURATION_MS=%d",time.Since(started).Milliseconds()))
                    return nil
                },
                func(c context.Context)error{
                    // Avoid claiming ALSA during delayed cloud inference.
                    // Source can be released after listen.stop, but the
                    // player starts only on actual backend tts.start.
                    started:=time.Now()
                    mark("PLAYER_START_BEGIN")
                    p,err:=devicePlayerStart(c,playerBin)
                    if err!=nil{return err}
                    player=p
                    mark(fmt.Sprintf("PLAYER_START_DURATION_MS=%d",time.Since(started).Milliseconds()))
                    return nil
                },allowed,func(k string){mark(k)})
            if e!=nil{return e}
            if player==nil{return errors.New("no reply player")}
            if e=player.drain(ctx);e!=nil{return e}
            fmt.Fprintf(os.Stderr,"JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=%d\n",i+1)
            fmt.Fprintf(os.Stderr,"JACOB_R5_ALSA_DRAIN_CONFIRMED_TURN=%d\n",i+1)
            return nil
        }()
        if errors.Is(turnErr,errAutoSessionEnded)&&i>0{
            mark("END_IDLE_OR_SERVER_GOODBYE")
            break
        }
        if turnErr!=nil{return turnErr}
        finished++
    }
    if finished<1{return errors.New("no completed turns")}
    fmt.Fprintf(os.Stderr,"JACOB_DIALOGUE_TURNS_COMPLETED=%d\n",finished)
    fmt.Fprintf(os.Stderr,"JACOB_R5_TURNS_COMPLETED=%d\n",finished)
    return nil
}
