#!/usr/bin/env python3
"""Execute the ACTUAL R5 phone heredoc, no mocks of its readiness decision."""
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
SCRIPT=(ROOT/"r5/run-r5-from-termux.sh").read_text()
START="<<'REMOTE_READY'\n"
END="\nREMOTE_READY\n"
assert SCRIPT.count(START)==1 and SCRIPT.count(END)==1
REMOTE=SCRIPT.split(START,1)[1].split(END,1)[0]
OUTCOME_START="<<'REMOTE_ENDED_OUTCOME' || echo R5_OUTCOME_RECEIPTS_UNAVAILABLE\n"
OUTCOME_END="\nREMOTE_ENDED_OUTCOME\n"
assert SCRIPT.count(OUTCOME_START)==1 and SCRIPT.count(OUTCOME_END)==1
OUTCOME=SCRIPT.split(OUTCOME_START,1)[1].split(OUTCOME_END,1)[0]
def outcome(trial):
 p=subprocess.run(["sh","-s","--",str(trial)],input=OUTCOME,
                  text=True,capture_output=True,timeout=5)
 return p.returncode,p.stdout.strip(),p.stderr
def check(trial,turn):
 p=subprocess.run(["sh","-s","--",str(trial),str(turn)],input=REMOTE,
                  text=True,capture_output=True,timeout=5)
 return p.returncode,p.stdout.strip(),p.stderr

class R5PhysicalPromptObservation(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.trial=pathlib.Path(self.tmp.name)/"v2-dialogue-trial-r5"
  self.trial.mkdir()
 def test_ready_first_without_any_log(self):
  (self.trial/"ready-turn-1").write_text("ready\n")
  self.assertEqual(check(self.trial,1)[:2],(0,"READY"))
 def test_ready_second_without_log_and_first_marker_only_does_not_count(self):
  (self.trial/"ready-turn-1").write_text("ready\n")
  self.assertEqual(check(self.trial,2)[:2],(0,"WAITING"))
  (self.trial/"ready-turn-2").write_text("ready\n")
  self.assertEqual(check(self.trial,2)[:2],(0,"READY"))
 def test_ready_third_even_if_log_is_a_directory(self):
  (self.trial/"controller.log").mkdir()
  (self.trial/"ready-turn-3").write_text("ready\n")
  self.assertEqual(check(self.trial,3)[:2],(0,"READY"))
 def test_finish_is_not_mistaken_for_microphone_ready(self):
  (self.trial/"exit").write_text("1")
  self.assertEqual(check(self.trial,3)[:2],(0,"ENDED"))
 def test_stale_ready_marker_after_exit_is_not_a_new_invitation(self):
  # Old READY sideband files survive for audit; a finished session cannot listen.
  (self.trial/"ready-turn-2").write_text("ready\n")
  (self.trial/"exit").write_text("0\n")
  self.assertEqual(check(self.trial,2)[:2],(0,"ENDED"))
 def test_ended_session_receipts_expose_first_turn_actual_failure(self):
  (self.trial/"exit").write_text("1\n")
  (self.trial/"restored").write_text("")
  (self.trial/"controller.log").write_text(
   "JACOB_DIALOGUE_BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1\n"
   "JACOB_AUTO_CONNECTOR_ERROR: failed to read frame header: EOF\n"
   "JACOB_V2_LAUNCHER_EXIT=1\n"
   "JACOB_V2_RESTORE=stock_processes_and_config_verified\n")
  rc,output,_=outcome(self.trial)
  self.assertEqual(rc,0)
  for marker in ("R5_SESSION_EXIT=1","R5_STOCK_RESTORED=yes",
                 "JACOB_V2_LAUNCHER_EXIT=1","JACOB_AUTO_CONNECTOR_ERROR:",
                 "JACOB_DIALOGUE_BACKEND_CLOSED_BEFORE_STT_CLOSE_CODE=-1"):
   self.assertIn(marker,output)
 def test_ended_session_shows_actual_recovery_not_confirmed(self):
  (self.trial/"exit").write_text("1\n")
  rc,output,_=outcome(self.trial)
  self.assertEqual(rc,0)
  self.assertIn("R5_STOCK_RESTORED=not_confirmed",output)
  self.assertIn("R5_DIAGNOSTIC=unavailable",output)
 def test_ended_flag_is_not_mislabeled_as_missing_next_mic(self):
  self.assertIn("ENDED)return 3",SCRIPT)
  self.assertIn("report_ended_session 2",SCRIPT)
  self.assertIn("fail R5_session_ended_before_turn_2",SCRIPT)
  self.assertIn("report_ended_session 3",SCRIPT)
 def test_missing_log_and_missing_marker_are_only_waiting(self):
  self.assertEqual(check(self.trial,1)[:2],(0,"WAITING"))
 def test_never_accepts_fake_turn(self):
  for turn in ("4","99","../2","2x"):
   rc,_,_=check(self.trial,turn)
   self.assertNotEqual(rc,0)
 def test_ignores_symlink_to_other_versions_ready(self):
  (self.trial/"ready-turn-1").write_text("ready\n")
  (self.trial/"ready-turn-2").symlink_to(self.trial/"ready-turn-1")
  self.assertEqual(check(self.trial,2)[:2],(0,"WAITING"))
 def test_not_using_any_log_parser_for_prompt(self):
  self.assertNotIn("controller.log",REMOTE)
  self.assertNotIn("awk",REMOTE)
  self.assertIn('ready-turn-$turn',REMOTE)
if __name__=="__main__":
 unittest.main()
