#!/usr/bin/env python3
"""Offline full-pin safety contract for first-turn six-lane Mini2 stage."""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
stage=(here/"install_firstmic_sixlane_from_termux.sh").read_text()
spec=importlib.util.spec_from_file_location("firstpin",here/"patch_firstturn_controller_current_pin.py")
pin=importlib.util.module_from_spec(spec);spec.loader.exec_module(pin)
NEW="b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c"
GO="87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a"
FOLLOW="8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795"
OLD="1"*64
CONTROLLER=f"""#!/bin/sh
verify_binary jacob_stream_capture {OLD} || exit 1
verify_binary jacob_followup_capture {FOLLOW} || exit 1
verify_binary jacob-auto-connector-arm {GO} || exit 1
"""

class TestFirstMicStage(unittest.TestCase):
 def test_bash_syntax(self):
  p=subprocess.run(["bash","-n",str(here/"install_firstmic_sixlane_from_termux.sh")],capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr.decode())
 def test_stage_only_no_live(self):
  self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',stage)
  self.assertNotIn('bash "$home/r4diag-phone.sh" --live',stage)
  self.assertIn("R4DIAG_FIRSTMIC_NO_VOICE_RUN",stage)
 def test_expected_release_pin_and_dynamic_active_digest(self):
  self.assertIn("newsha="+NEW,stage)
  self.assertIn("v2-firstmic-sixlanes-diag-20261211/jacob_stream_capture",stage)
  self.assertIn("oldsha=$(remote",stage)
  self.assertIn('legacysha=$(remote',stage)
 def test_guard_go_and_second_unmodified_exact_SHA(self):
  self.assertIn("gosha="+GO,stage)
  self.assertIn("followsha="+FOLLOW,stage)
  self.assertIn('sha "$followup"',stage)
  self.assertIn('sha "$go"',stage)
 def test_controller_only_first_digest_rewrite(self):
  modified=pin.patch(CONTROLLER,OLD,NEW)
  self.assertEqual(modified.replace(NEW,OLD,1),CONTROLLER)
  self.assertEqual(modified.count(GO),CONTROLLER.count(GO))
  self.assertEqual(modified.count(FOLLOW),CONTROLLER.count(FOLLOW))
 def test_patch_reject_mismatch_and_duplicates(self):
  for source,current in ((CONTROLLER,"2"*64),(CONTROLLER+CONTROLLER,OLD)):
   with self.assertRaises(ValueError):pin.patch(source,current,NEW)
 def test_controller_patcher_exact_commit_blob(self):
  self.assertIn("cb39ab564e7c22e82e2c61f6a166de81a7d32cd1/r4diag/patch_firstturn_controller_current_pin.py",stage)
  self.assertIn("cff7374f5ea7f5c4d6c170bf0c4e1003920f1772",stage)
 def test_restore_guard_pre_and_post(self):
  self.assertIn('bash "$home/r4diag-phone.sh" --verify',stage)
  self.assertIn("pidof maind",stage)
  self.assertIn("pidof quasar_launcher2",stage)
  self.assertIn("[ -f \"$trial/restored\" ]",stage)
 def test_original_r4_and_guardian_protected(self):
  self.assertIn('oldr4="$stage/v2-binaries-r4/jacob_stream_capture"',stage)
  self.assertIn('sh -n "$ctl"',stage)
  self.assertIn("R4DIAG_FIRSTMIC_ORIGINAL_R4_ELF_UNTOUCHED",stage)
 def test_unique_backup_names(self):
  self.assertIn("before-firstmic-20261211",stage)
  self.assertIn("pre-firstmic-20261211",stage)
  self.assertIn("firstmic-20261211.new",stage)
  self.assertNotIn("before-alsach-20261211",stage)
 def test_remote_transaction_has_rollback(self):
  for marker in ('cp -p "$ctl" "$ctl_backup"',
   'ln "$fix" "$bin_backup"',
   'if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi',
   'trap rollback EXIT','mv "$new_bin" "$fix"','mv "$new_ctl" "$ctl"'):
   self.assertIn(marker,stage)
 def test_first_mic_from_min2_stage_and_no_stock_mutation(self):
  self.assertIn('fix="$base/jacob_stream_capture"',stage)
  for marker in ("killall","reboot","systemctl disable","q stop","q start"):
   self.assertNotIn(marker,stage)
 def test_staged_receipts_after_phone_verified(self):
  self.assertIn("R4DIAG_FIRSTMIC_STAGED_READY_SEPARATE_LIVE",stage)
  self.assertIn("R4DIAG_FIRSTMIC_ALICE_STOCK_UNTOUCHED",stage)
 def test_no_legacy_go_or_followup_digest_rotation(self):
  self.assertNotIn('old_go_sha=',stage)
  self.assertNotIn('patch_phone_new_go_digest.py',stage)
  self.assertIn('verify_binary',pin.PATTERN.pattern)

if __name__=="__main__":
 unittest.main()
