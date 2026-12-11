package main

// These are host tests of the *actual* isolated R5 coordinator, not only
// an abstract state machine. A live cloud/ALSA result must be verified apart.
import (
  "os"
  "strings"
  "testing"
  "time"
)

func TestR5MaximumTurnsFailsBeforeAnyDeviceAction(t *testing.T) {
  for _,tc:=range []struct{raw string;valid bool;want int}{
    {"0",false,0},{"17",false,0},{"100",false,0},{"",false,0},
    {" 3 ",false,0},{"-1",false,0},{"3",true,3},{"16",true,16},
  } {
    n,e:=r5TurnCount(tc.raw)
    if (e==nil)!=tc.valid || n!=tc.want {
      t.Fatalf("limit %q got %d,%v, want valid=%t",tc.raw,n,e,tc.valid)
    }
  }
}

func TestR5BudgetScalesBeyondR4(t *testing.T) {
  for _,n:=range []int{1,3,16} {
    d,e:=r5TurnBudget(n)
    if e!=nil{t.Fatal(e)}
    if d <= 160*time.Second && n>=3{t.Fatalf("R4 two turn budget reused for %d",n)}
  }
  for _,n:=range []int{0,17,100}{
    if _,e:=r5TurnBudget(n);e==nil {t.Fatalf("invalid max turns %d accepted",n)}
  }
}

func TestR5RejectsLaunchWithoutOwnOptinBeforeDeviceAccess(t *testing.T){
  saved:=os.Args
  t.Cleanup(func(){os.Args=saved})
  os.Args=[]string{"r5","--auto-device-dialogue","/R5/missing"}
  t.Setenv("JACOB_DIALOGUE_OPTIN","yes_two_turns")
  t.Setenv("JACOB_R5_MAX_TURNS","3")
  if e:=runDeviceDialogueR5();e==nil || !strings.Contains(e.Error(),"EXPLICIT_OPTIN"){
    t.Fatalf("unexpected R4 optin accepted: %v",e)
  }
  t.Setenv("JACOB_DIALOGUE_OPTIN","yes_r5_multiturn")
  t.Setenv("JACOB_R5_MAX_TURNS","100")
  if e:=runDeviceDialogueR5();e==nil || !strings.Contains(e.Error(),"MAX_TURNS_INVALID"){
    t.Fatalf("invalid count did not fail before device: %v",e)
  }
}

func TestR5GuardianPoliciesStillAvailableOnExactPath(t *testing.T){
  code,err:=os.ReadFile("device-dialogue.go")
  if err!=nil{t.Fatal(err)}
  s:=string(code)
  for _,must:=range []string{
    "source.release(c)", "player.drain(ctx)",
    "leonXOpenSession(ctx,cfg)",
    "session.Close()", "deviceSourceStartR5(ctx,sourcePath,i!=0,i+1,dir)",
    "JACOB_R5_SESSION_OPEN_COUNT=1",
    "JACOB_DIALOGUE_TURNS_COMPLETED",
    "JACOB_R5_ALSA_DRAIN_CONFIRMED_TURN",
    "r5TurnCount(os.Getenv",
  } {
    if !strings.Contains(s,must){t.Errorf("missing R5 invariant %q",must)}
  }
  if strings.Count(s,"session,e=leonXOpenSession(ctx,cfg)")!=1 {
    t.Fatal("multiple cloud session open call sites")
  }
}

func TestR5DoesNotReintroduceLocalVolumeGateOrTouchStock(t *testing.T){
  b,e:=os.ReadFile("device-dialogue.go")
  if e!=nil{t.Fatal(e)}
  s:=string(b)
  for _,bad:=range []string{
    "CALIBRATION_CHUNKS","START_STREAK","NOISE_MULTIPLIER",
    "killall","quasar/q","reboot","systemctl","v2-binaries-r4diag",
    "v2-binaries-r4/","v2-dialogue-trial-r4diag.sh",
  }{
    if strings.Contains(s,bad){t.Errorf("forbidden legacy code %q",bad)}
  }
}
