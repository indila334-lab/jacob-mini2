#!/usr/bin/env python3
"""Offline safety and pin checks for Go-only first-input diagnostic stage.

No SSH, no Mini2, no cloud, no credentials. Host-only integration contract.
"""
from pathlib import Path
import subprocess
import unittest

here=Path(__file__).parent
stage=(here/"install_firstinput_numeric_from_termux.sh").read_text()
old="1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387"
new="87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a"
raw="d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3"
legacy="22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5"

class NumericFirstInputStage(unittest.TestCase):
 def test_bash_syntax(self):
  p=subprocess.run(["bash","-n",str(here/"install_firstinput_numeric_from_termux.sh")],capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr)
 def test_only_stage_no_live(self):
  self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',stage)
  self.assertNotIn('bash "$phone" --live',stage)
  self.assertNotIn('bash "$home/r4diag-phone.sh" --live',stage)
  self.assertIn("R4DIAG_GOINPUT_NO_VOICE_RUN",stage)
 def test_exact_published_elf_and_previous_real_go(self):
  for token in ("newsha="+new,"requiredold="+old,"rawsha="+raw,"legacysha="+legacy):
   self.assertIn(token,stage)
  self.assertIn("v2-dialogue-connector-firstinput-numeric-20261211/jacob-auto-connector-arm",stage)
  self.assertIn('sha256sum "$tmp/connector.arm"',stage)
 def test_dynamic_current_go_still_checked_against_old_and_controller(self):
  self.assertIn('oldsha=$(remote "set -eu;',stage)
  self.assertIn('[ "$oldsha" = "$requiredold" ]',stage)
  self.assertIn('"$oldsha" "$newsha"',stage)
  self.assertIn('patch_go_controller_current_pin.py',stage)
 def test_original_r4_and_existing_raw_vqe_followup_protected(self):
  self.assertIn('oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"',stage)
  self.assertIn('[ "$(sha "$oldr4")" = "$legacysha" ]',stage)
  self.assertIn('[ "$(sha "$raw")" = "$rawsha" ]',stage)
  self.assertIn("R4DIAG_GOINPUT_ORIGINAL_R4_GO_UNTOUCHED",stage)
 def test_stock_and_previous_restored_required(self):
  self.assertIn("pidof maind",stage)
  self.assertIn("pidof quasar_launcher2",stage)
  self.assertIn("trial/restored",stage)
  self.assertIn("stock ||",stage)
  self.assertIn('bash "$home/r4diag-phone.sh" --verify',stage)
 def test_phone_patcher_is_hash_locked_and_prepared_before_remote_commit(self):
  self.assertIn("66398abb9692a7da1fa4595d069af0ddcb2d96a2/r4diag/patch_phone_new_go_digest.py",stage)
  self.assertIn("8735250a00d164165e2720374049d60abe6fac74",stage)
  self.assertIn('"$tmp/patched-phone.sh" "$requiredold" "$newsha"',stage)
  self.assertLess(stage.index('python3 "$tmp/patch_phone.py"'),stage.index("REMOTE_COMMIT'"))
 def test_existing_phone_original_payload_is_untouched(self):
  self.assertIn('orig_phone_sha=$(sha256sum "$phone"',stage)
  self.assertIn('cp -p "$phone" "$phone_backup"',stage)
  self.assertIn('mv "$tmp/patched-phone.sh" "$phone"',stage)
  self.assertIn('bash "$phone" --verify || fail new_phone_remote_verifier_failed',stage)
 def test_unique_backups_and_archive(self):
  self.assertIn("before-firstinputnum-20261211",stage)
  self.assertIn("pre-firstinputnum-20261211",stage)
  self.assertIn("firstinputnum-20261211.new",stage)
  self.assertNotIn("before-goearly-20261211",stage)
 def test_remote_rollback_on_post_phone_failure(self):
  for anchor in ("remote_installed=yes","if [ \"$remote_installed\" = yes ]",
   "REMOTE_ROLLBACK","R4DIAG_GOINPUT_REMOTE_ROLLBACK_TO_PRIOR_VERIFIED",
   'cp -p "$ctl_backup" "$ctl"', 'ln "$bin_backup" "$fix"'):
   self.assertIn(anchor,stage)
 def test_phone_backup_rollback_on_failure(self):
  for anchor in ('if [ "$phone_installed" = yes ]',
   'cp -p "$phone_backup" "$phone"',
   "R4DIAG_GOINPUT_PHONE_ROLLBACK=yes"):
   self.assertIn(anchor,stage)
 def test_no_stock_modification(self):
  for token in ("q stop","q start","systemctl disable","reboot","quasar.cfg >","killall"):
   self.assertNotIn(token,stage)
 def test_still_guard_one_client_and_trusted_syntax(self):
  for token in ('[ ! -e "$trial/client.json" ]',
   'sh -n "$ctl"',"sh -n '$guard'",'sh -n "$tmp/patched.sh"'):
   self.assertIn(token,stage)
 def test_only_13_host_contracts(self):
  self.assertEqual(stage.count("REMOTE_COMMIT"),2)
  self.assertEqual(stage.count("<<\'REMOTE_ROLLBACK\'"),1)
  self.assertEqual(stage.count("\nREMOTE_ROLLBACK\n"),1)

if __name__=="__main__":
 unittest.main()
