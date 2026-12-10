package main
import (
    "bytes"
    "context"
    "os"
    "path/filepath"
    "strings"
    "testing"
    "time"
)
func helperDeviceScript(t *testing.T,body string)string{
    t.Helper()
    p:=filepath.Join(t.TempDir(),"fake-device")
    e:=os.WriteFile(p,[]byte("#!/bin/sh\nset -eu\n"+body+"\n"),0700)
    if e!=nil{t.Fatal(e)}
    return p
}
func TestDeviceSourceReleasePrecedesPlayback(t *testing.T){
    path:=helperDeviceScript(t,"case \"$1\" in --stream-one-turn-ack|--stream-followup-ack) ;; *) exit 2 ;; esac\n"+
      "dd if=/dev/zero bs=1920 count=1 2>/dev/null\n"+
      "dd bs=1 count=1 <&0 >/dev/null 2>/dev/null\n"+
      "printf 'JACOB_SOURCE_RELEASED_V1\\n' >&3")
    ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second);defer cancel()
    for _,followup:=range []bool{false,true}{
        source,e:=deviceSourceStart(ctx,path,followup)
        if e!=nil{t.Fatal(e)}
        b,idle,e:=source.awaitFirst(ctx,followup)
        if e!=nil||idle||len(b)!=1920||!bytes.Equal(b,make([]byte,1920)){source.abort();t.Fatal(e,idle,len(b))}
        if e=source.release(ctx);e!=nil{source.abort();t.Fatal(e)}
        source.abort()
    }
}
func TestDeviceSourceNoReceiptFailsClosed(t *testing.T){
    path:=helperDeviceScript(t,"dd if=/dev/zero bs=1920 count=1 2>/dev/null\n"+
        "dd bs=1 count=1 <&0 >/dev/null 2>/dev/null\nexit 1")
    ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second);defer cancel()
    source,e:=deviceSourceStart(ctx,path,false)
    if e!=nil{t.Fatal(e)}
    defer source.abort()
    _,_,e=source.awaitFirst(ctx,false)
    if e!=nil{t.Fatal(e)}
    if e=source.release(ctx);e==nil{t.Fatal("missing source receipt accepted")}
}
func TestDevicePlaybackDrainValidated(t *testing.T){
    path:=helperDeviceScript(t,"[ \"$1\" = --play-stdin ]\n"+
        "size=$(wc -c | tr -d ' ')\n[ $((size % 4)) -eq 0 ]\n"+
        "printf 'PCM_PLAYBACK_DRAINED_FRAMES=%s\\n' \"$((size / 4))\"")
    ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second);defer cancel()
    player,e:=devicePlayerStart(ctx,path)
    if e!=nil{t.Fatal(e)}
    defer player.abort()
    data:=make([]byte,4800*4)
    if n,e:=player.write(ctx,data);e!=nil||n!=len(data){t.Fatal(n,e)}
    if e=player.drain(ctx);e!=nil{t.Fatal(e)}
}
func TestDevicePlaybackWrongReceiptRejected(t *testing.T){
    path:=helperDeviceScript(t,"cat >/dev/null\nprintf 'PCM_PLAYBACK_DRAINED_FRAMES=100\\n'")
    ctx,cancel:=context.WithTimeout(context.Background(),3*time.Second);defer cancel()
    player,e:=devicePlayerStart(ctx,path)
    if e!=nil{t.Fatal(e)}
    defer player.abort()
    data:=make([]byte,400*4)
    if n,e:=player.write(ctx,data);e!=nil||n!=len(data){t.Fatal(n,e)}
    if e=player.drain(ctx);e==nil{t.Fatal("incorrect playback count accepted")}
}
func TestDeviceExecutableRejectsSymlink(t *testing.T){
    dir:=t.TempDir()
    target:=filepath.Join(dir,"target")
    if e:=os.WriteFile(target,[]byte("#!/bin/sh\nexit 0\n"),0700);e!=nil{t.Fatal(e)}
    if e:=os.Symlink(target,filepath.Join(dir,"fake"));e!=nil{t.Fatal(e)}
    if _,e:=deviceExecutable(dir,"fake");e==nil{t.Fatal("symlink accepted")}
    if p,e:=deviceExecutable(dir,"target");e!=nil||p!=target{t.Fatal(p,e)}
    if _,e:=deviceExecutable(dir,"../target");e==nil{t.Fatal("traversal accepted")}
}
func TestDeviceOwnerNeverStartsServices(t *testing.T){
    b,e:=os.ReadFile("device-dialogue.go");if e!=nil{t.Fatal(e)}
    s:=string(b)
    for _,bad:=range []string{"quasar/q","q stop","q start","systemctl","reboot","sh -c","sudo "}{
        if strings.Contains(s,bad){t.Errorf("service management fragment %q in device coordinator",bad)}
    }
}
