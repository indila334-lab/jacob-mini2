package main
import (
    "errors"
    "io"
    "os"
    "path/filepath"
    "strings"
    "testing"
)
type r5BrokenLog struct{}
func (r5BrokenLog)Write(p []byte)(int,error){return 0,errors.New("simulated controller.log unavailable")}

func TestR5RustWakeWritesIndependentReadyMarkerWithoutLog(t *testing.T) {
    tmp:=t.TempDir()
    stage:=filepath.Join(tmp,"v2-dialogue-trial-r5")
    if e:=os.Mkdir(stage,0700);e!=nil{t.Fatal(e)}
    // The following tests do NOT give the observer an actual Mini2 path;
    // assign only fixture's private directory, after production constructor.
    w:=newR5ReadyObserver(r5BrokenLog{},"/dev/shm/jacob-frontend.TEST/v2-binaries-r5",1,false)
    w.dir=stage
    chunks:=[]string{"09:00:00 I source\n","JACOB_ST","REAM_ARMED","\n","JACOB_STREAM_ARMED\n"}
    for _,chunk:=range chunks{
      n,e:=w.Write([]byte(chunk))
      if e!=nil||n!=len(chunk){t.Fatalf("writer vetoed voice n=%d err=%v",n,e)}
    }
    data,e:=os.ReadFile(filepath.Join(stage,"ready-turn-1"))
    if e!=nil||string(data)!="ready\n"{t.Fatalf("ready marker missing despite unavailable log: %s %v",data,e)}
    names,e:=os.ReadDir(stage);if e!=nil||len(names)!=1{t.Fatalf("more than one marker: %v %v",names,e)}
}
func TestR5FollowupNeverUsesFirstArmOrWrongTurn(t *testing.T){
    dir:=t.TempDir()
    w:=newR5ReadyObserver(io.Discard,"/dev/shm/jacob-frontend.TEST/v2-binaries-r5",3,true)
    w.dir=dir
    _,_=w.Write([]byte("JACOB_STREAM_ARMED\nJACOB_FOLLOWUP_ARMED\n"))
    if _,e:=os.Stat(filepath.Join(dir,"ready-turn-3"));!os.IsNotExist(e){t.Fatal("arm emitted early ready",e)}
    _,_=w.Write([]byte("JACOB_FOLLOWUP_LISTENING_READY\n"))
    if _,e:=os.Stat(filepath.Join(dir,"ready-turn-3"));e!=nil{t.Fatal(e)}
    if _,e:=os.Stat(filepath.Join(dir,"ready-turn-2"));!os.IsNotExist(e){t.Fatal("wrong turn ready")}
}
func TestR5OversizedLineIsNotTreatedAsReadiness(t *testing.T){
    dir:=t.TempDir()
    w:=newR5ReadyObserver(io.Discard,"/dev/shm/jacob-frontend.TEST/v2-binaries-r5",2,true)
    w.dir=dir
    w.Write([]byte(strings.Repeat("X",1000)+"JACOB_FOLLOWUP_LISTENING_READY\n"))
    if _,e:=os.Stat(filepath.Join(dir,"ready-turn-2"));!os.IsNotExist(e){t.Fatal("overlong garbage accepted")}
    w.Write([]byte("JACOB_FOLLOWUP_LISTENING_READY\n"))
    if _,e:=os.Stat(filepath.Join(dir,"ready-turn-2"));e!=nil{t.Fatal("next valid line not observed",e)}
}
func TestR5UnavailableSidebandIsWarningNotPCMStop(t *testing.T){
    w:=newR5ReadyObserver(r5BrokenLog{},"/dev/shm/jacob-frontend.TEST/v2-binaries-r5",2,true)
    w.dir="/nonexistent/no-such-r5-log-dir"
    payload:=[]byte("JACOB_FOLLOWUP_LISTENING_READY\n")
    n,e:=w.Write(payload)
    if n!=len(payload)||e!=nil{t.Fatalf("unavailable marker vetoed capture %d %v",n,e)}
}
func TestR5SidebandPathOnlyR5AndTrustedStage(t *testing.T){
 for _,bad:=range []string{"","/tmp/v2-binaries-r5","/dev/shm/jacob-frontend.bad../../v2-binaries-r5","/dev/shm/jacob-frontend.ABC/v2-binaries-r4diag"}{
  if dir:=r5StateDirFromBinaries(bad);dir!=""{t.Fatalf("accepted unsafe %q => %q",bad,dir)}
 }
 got:=r5StateDirFromBinaries("/dev/shm/jacob-frontend.ABC123/v2-binaries-r5")
 want:="/dev/shm/jacob-frontend.ABC123/v2-dialogue-trial-r5"
 if got!=want{t.Fatalf("dir=%q expected=%q",got,want)}
}
