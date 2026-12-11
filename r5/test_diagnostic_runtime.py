#!/usr/bin/env python3
"""Exercise the ACTUAL R5 shell fragments with fake Go exit, broken text logs.
No column access and no hardware commands. Keeps Go/recovery truth separate."""
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CONTROLLER=(ROOT/"r5/v2-dialogue-trial-r5.sh").read_text()
DSTART="report_completed_turns() {\n"
DEND="\npreflight() {\n"
GOSTART='  turn_rc=0\n  await_child 1 || turn_rc=$?\n'
GOEND='  ! muted || die mic_muted_after_turn\n'
STATUSSTART=" status)\n"
STATUSEND="  ;;\n *) exit 2 ;;"
def between(source,start,end):
 assert source.count(start)==1,(start,source.count(start))
 i=source.index(start)
 assert source.count(end, i)==1,(end,source.count(end,i))
 j=source.index(end,i)
 return source[i:j]
DIAG=between(CONTROLLER,DSTART,DEND)
GO=between(CONTROLLER,GOSTART,GOEND)
STATUS=between(CONTROLLER,STATUSSTART,STATUSEND)

def simulate_go(trial, exit_code, fake_sed=False):
 # This uses the checked-in production Go-exit branch and diagnostic function,
 # with only awaited child/recovery replaced by fixture implementations.
 script="set -eu\n"+DIAG+"""
say(){ printf '%s\n' "$*"; }
die(){ say "JACOB_CONVERSATION_ERROR=$1";exit 1; }
await_child(){ return "$fake_exit"; }
d=$1; fake_exit=$2; turns=3
trap 'printf "TEST_RESTORE_TRIGGERED=yes\n"' EXIT
"""+GO+"""
printf 'AFTER_GO_AND_DIAGNOSTIC_CONTINUES=yes\n'
"""
 env=os.environ.copy()
 if fake_sed:
  # Force the real reporter's sed command to fail, not the dialogue.
  binpath=trial.parent/"fakebin"
  binpath.mkdir(exist_ok=True)
  (binpath/"sed").write_text("#!/bin/sh\nexit 12\n")
  (binpath/"sed").chmod(0o700)
  env["PATH"]=str(binpath)+os.pathsep+env.get("PATH","/usr/bin:/bin")
 return subprocess.run(["sh","-c",script,"r5-fixture",str(trial),str(exit_code)],capture_output=True,text=True,env=env)

def simulate_status(trial):
 script="set -eu\nsay(){ printf '%s\n' \"$*\"; }\ndie(){ say \"JACOB_CONVERSATION_ERROR=$1\";exit 1; }\nd=$1\ncase status in\n"+STATUS+"  ;;\nesac\n"
 return subprocess.run(["sh","-c",script,"r5-fixture",str(trial)],capture_output=True,text=True)

class R5DiagnosticsRuntime(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.trial=pathlib.Path(self.tmp.name)/"r5_trial"
  self.trial.mkdir()
 def log(self,line):
  (self.trial/"controller.log").write_text(line)
 def check_not_overridden(self,result,accepted="unconfirmed"):
  self.assertEqual(result.returncode,0,result.stderr+result.stdout)
  self.assertIn("JACOB_V2_LAUNCHER_EXIT=0",result.stdout)
  self.assertIn("JACOB_R5_GO_RESULT=exit_zero",result.stdout)
  self.assertIn("JACOB_R5_THREE_TURN_ACCEPTANCE="+accepted,result.stdout)
  self.assertIn("AFTER_GO_AND_DIAGNOSTIC_CONTINUES=yes",result.stdout)
  self.assertIn("TEST_RESTORE_TRIGGERED=yes",result.stdout)
 def test_three_turns_is_confirmed(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=3\n")
  self.check_not_overridden(simulate_go(self.trial,0),"pass")
 def test_missing_log_does_not_veto_go_or_recovery(self):
  self.check_not_overridden(simulate_go(self.trial,0))
 def test_missing_completion_marker_does_not_veto_go(self):
  self.log("JACOB_FOLLOWUP_ARMED\n")
  self.check_not_overridden(simulate_go(self.trial,0))
 def test_corrupted_completion_marker_does_not_veto_go(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=!!!\n")
  self.check_not_overridden(simulate_go(self.trial,0))
 def test_impossible_99_turn_marker_is_diagnostic_not_failure(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=99\n")
  x=simulate_go(self.trial,0)
  self.check_not_overridden(x)
  self.assertIn("JACOB_R5_DIAGNOSTIC=inconsistent actual=99 expected=1..3",x.stdout)
 def test_two_turns_is_real_but_not_three_turns(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=2\n")
  self.check_not_overridden(simulate_go(self.trial,0),"not_reached")
 def test_sed_diagnostic_failure_cannot_turn_go_success_into_failure(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=3\n")
  self.check_not_overridden(simulate_go(self.trial,0,fake_sed=True))
 def test_real_go_error_wins_even_with_fake_success_marker(self):
  self.log("JACOB_DIALOGUE_TURNS_COMPLETED=3\n")
  x=simulate_go(self.trial,7)
  self.assertNotEqual(x.returncode,0)
  self.assertIn("JACOB_V2_LAUNCHER_EXIT=7",x.stdout)
  self.assertIn("JACOB_CONVERSATION_ERROR=R5_GO_EXIT_NONZERO_actual_7",x.stdout)
  self.assertNotIn("JACOB_R5_THREE_TURN_ACCEPTANCE=pass",x.stdout)
  self.assertNotIn("AFTER_GO_AND_DIAGNOSTIC_CONTINUES=yes",x.stdout)
  self.assertIn("TEST_RESTORE_TRIGGERED=yes",x.stdout)
 def test_status_can_confirm_restoration_without_log(self):
  (self.trial/"restored").touch()
  (self.trial/"exit").write_text("0\n")
  x=simulate_status(self.trial)
  self.assertEqual(x.returncode,0,x.stderr+x.stdout)
  self.assertIn("reason=status_log_unreadable",x.stdout)
  self.assertIn("JACOB_V2_RESTORE=confirmed",x.stdout)
  self.assertIn("JACOB_V2_TRIAL_COMPLETE",x.stdout)
 def test_status_real_recovery_failure_not_hidden_by_missing_log(self):
  (self.trial/"exit").write_text("0\n")
  x=simulate_status(self.trial)
  self.assertNotEqual(x.returncode,0)
  self.assertIn("JACOB_V2_RESTORE=NOT_CONFIRMED",x.stdout)
 def test_status_keeps_real_go_exit_failure(self):
  (self.trial/"restored").touch()
  (self.trial/"exit").write_text("1\n")
  x=simulate_status(self.trial)
  self.assertNotEqual(x.returncode,0)
  self.assertIn("JACOB_V2_RESTORE=confirmed",x.stdout)
  self.assertNotIn("JACOB_V2_TRIAL_COMPLETE",x.stdout)
 def test_actual_controller_retains_guardian_restoration(self):
  self.assertIn("trap restore EXIT",CONTROLLER)
  self.assertIn("JACOB_V2_RESTORE=stock_processes_and_config_verified",CONTROLLER)
  self.assertIn("JACOB_V2_RESTORE=FAILED",CONTROLLER)
if __name__=="__main__":
 unittest.main()
