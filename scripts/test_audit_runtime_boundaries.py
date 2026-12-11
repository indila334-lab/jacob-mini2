#!/usr/bin/env python3
"""Offline regression: distinguish our SOFT gate from actual network failures."""
import importlib.util
import pathlib
import unittest

here=pathlib.Path(__file__).parent
spec=importlib.util.spec_from_file_location("audit",here/"audit_runtime_boundaries.py")
audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)

class GateAuditTest(unittest.TestCase):
 def test_original_gate_computes_270_from_135_and_says_local_blocker(self):
  log="JACOB_FOLLOWUP_GATE_CAL_MEAN=135\nJACOB_FOLLOWUP_GATE_LISTEN_PEAK=99\nJACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD=0\n"
  result="\n".join(audit.audit(log))
  self.assertIn("= 270",result)
  self.assertIn("99",result)
  self.assertIn("НАШ БЛОКЕР",result)
  self.assertIn("НЕ ошибка GitHub/Termux/XiaoZhi",result)
 def test_successful_r4_bypass_marks_two_turns_and_restore(self):
  log=("JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE\n"
       "JACOB_DIALOGUE_TURNS_COMPLETED=2\n"
       "JACOB_V2_RESTORE=confirmed\n"
       "JACOB_V2_TRIAL_COMPLETE\n")
  result="\n".join(audit.audit(log))
  self.assertIn("заслонка отключена",result)
  self.assertIn("реплик: 2",result)
  self.assertIn("Алисы: подтверждён",result)
  self.assertNotIn("НАШ БЛОКЕР",result)
 def test_missing_levels_does_not_invent_error(self):
  result="\n".join(audit.audit("JACOB_DIALOGUE_INPUT_STOP_SENT\n"))
  self.assertIn("причина НЕ установлена",result)
 def test_single_peak_above_threshold_not_proof_of_streak(self):
  result="\n".join(audit.audit(
   "JACOB_FOLLOWUP_GATE_CAL_MEAN=25\n"
   "JACOB_FOLLOWUP_GATE_LISTEN_PEAK=60\n"
   "JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD=1\n"))
  self.assertIn("= 50",result)
  self.assertIn("Превышений старой границы: 1",result)
  self.assertNotIn("НАШ БЛОКЕР",result)
 def test_does_not_copy_audio_transcript_credentials_or_user_text(self):
  log=('TOKEN=private-secrets\n'
       'JACOB_DIALOGUE_REPLY_TEXT=private-transcript\n'
       'JACOB_FOLLOWUP_GATE_CAL_MEAN=135\n')
  result="\n".join(audit.audit(log))
  self.assertNotIn("private",result)
  self.assertNotIn("secrets",result)
  self.assertNotIn("transcript",result)
  self.assertIn("270",result)
 def test_does_not_consider_non_numeric_injected_threshold(self):
  result="\n".join(audit.audit(
    "JACOB_FOLLOWUP_GATE_CAL_MEAN=135\x1b[0m\n"
    "JACOB_FOLLOWUP_GATE_LISTEN_PEAK=99\n"))
  self.assertIn("не хватает калибровки",result)
 def test_all_low_peak_without_calibration_cannot_diagnose_gate(self):
  result="\n".join(audit.audit("JACOB_FOLLOWUP_GATE_LISTEN_PEAK=3\n"))
  self.assertIn("причина НЕ установлена",result)
 def test_hardware_stock_restoration_not_implied_by_two_turns(self):
  result="\n".join(audit.audit("JACOB_DIALOGUE_TURNS_COMPLETED=2\n"))
  self.assertIn("Алисы: не подтверждён",result)
if __name__=="__main__":
 unittest.main()
