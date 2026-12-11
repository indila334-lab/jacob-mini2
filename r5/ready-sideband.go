package main

// R5 readiness sideband. The user's prompts must NOT depend on controller.log:
// a read-only/failed log sink is telemetry loss, not a reason to block a real
// Rust source or an actual XiaoZhi session. Only exact pinned Rust readiness
// lines cause atomic small marker files. No audio, text, tokens or transcripts.
import (
    "io"
    "os"
    "path/filepath"
    "strconv"
    "strings"
)

type r5ReadyObserver struct {
    out io.Writer
    dir string
    turn int
    want string
    line []byte
    overflow bool
    signalled bool
}

// This writer deliberately always acknowledges the bytes. A broken stderr
// stream, a failed marker write or missing log is NEVER an audio I/O failure.
func (w *r5ReadyObserver) Write(data []byte) (int,error) {
    if w.out != nil { _,_ = w.out.Write(data) }
    for _,b := range data {
        if b == '\n' {
            if !w.overflow && !w.signalled && strings.TrimSpace(string(w.line)) == w.want {
                w.publish()
            }
            w.line = w.line[:0]
            w.overflow = false
            continue
        }
        if len(w.line) < 512 && !w.overflow {
            w.line=append(w.line,b)
        } else {
            w.overflow = true
        }
    }
    return len(data),nil
}

func (w *r5ReadyObserver) publish() {
    // At most one attempted sideband marker for each actual Rust capture.
    w.signalled=true
    if w.dir=="" || w.turn<1 || w.turn>16{return}
    file,err:=os.CreateTemp(w.dir,".ready-turn-"+strconv.Itoa(w.turn)+".*")
    if err!=nil{return}
    temp:=file.Name()
    defer os.Remove(temp)
    if _,err=file.WriteString("ready\n");err!=nil{
        _=file.Close()
        return
    }
    if err=file.Close();err!=nil{return}
    // Absolute user owned R5 folder only; atomic visible marker after close.
    _=os.Rename(temp,filepath.Join(w.dir,"ready-turn-"+strconv.Itoa(w.turn)))
}
func r5StateDirFromBinaries(dir string) string {
    if filepath.Base(dir)!="v2-binaries-r5" {return ""}
    stage:=filepath.Dir(dir)
    const prefix="/dev/shm/jacob-frontend."
    if !strings.HasPrefix(stage,prefix) {return ""}
    suffix:=strings.TrimPrefix(stage,prefix)
    if suffix==""{return ""}
    for _,ch:=range suffix {
        if !((ch>='A'&&ch<='Z')||(ch>='a'&&ch<='z')||(ch>='0'&&ch<='9')){return ""}
    }
    return filepath.Join(stage,"v2-dialogue-trial-r5")
}
func newR5ReadyObserver(out io.Writer,dir string,turn int,followup bool) *r5ReadyObserver {
    marker:="JACOB_STREAM_ARMED"
    if followup {marker="JACOB_FOLLOWUP_LISTENING_READY"}
    return &r5ReadyObserver{out:out,dir:r5StateDirFromBinaries(dir),turn:turn,want:marker}
}
