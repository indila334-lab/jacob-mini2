#!/usr/bin/env python3
"""Host-only R4diag follow-up ALSA channel probe stage integrity regression."""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
stage=(here/"install_followup_nogate_from_termux.sh").read_text()
spec=importlib.util.spec_from_file_location("rotator",here/"patch_followup_controller_current_pin.py")
rotator=importlib.util.module_from_spec(spec);spec.loader.exec_module(rotator)
OLD="8b15155a054271d724c649e0be5f6edf42e8abe19a43b9ccacf14b637b66d795"
NEW="76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6"
FIRST="b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c"
GO="87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a"
R4FOLLOW="4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e"
CONTROLLER=(
    "#!/bin/sh\n"
    +f" verify_binary jacob_stream_capture {'b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c'} || die rust\n"
    +f" verify_binary jacob-auto-connector-arm {GO} || die go\n"
    +f" verify_binary jacob_followup_capture {OLD} || die followup\n"
    +" stock_config && stock_up || die stock\n"
)

class R4NoGateStage(unittest.TestCase):
 def test_bash_syntax(self):
  p=subprocess.run(["bash","-n",str(here/"install_followup_nogate_from_termux.sh")],capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr)
 def test_r2_r3_r4_existing_stock_verifier_before_change(self):
  self.assertIn('bash "$home/r4diag-phone.sh" --verify',stage)
  self.assertIn("pidof maind",stage)
  self.assertIn("pidof quasar_launcher2",stage)
  self.assertIn("[ -f '$trial/restored' ];",stage)
  self.assertIn("sh -n '$guard'",stage)
 def test_exact_published_elf_sha_and_original_r4_sha(self):
  self.assertIn("newsha="+NEW,stage)
  self.assertIn("oldsha="+OLD,stage)
  self.assertIn("legacysha="+R4FOLLOW,stage)
  self.assertIn("v2-followup-no-local-gate-20261211/jacob_followup_capture",stage)
  self.assertIn('sha256sum "$tmp/followup.elf"',stage)
 def test_keep_go_first_reply_unmodified_and_check_sha(self):
  self.assertIn("gosha="+GO,stage)
  self.assertIn("'$base/jacob-auto-connector-arm'",stage)
  self.assertIn("[ \"$(sha \"$go\")\" = \"$gosha\" ]",stage)
  self.assertNotIn('newsha='+GO,stage)
 def test_controller_only_followup_digest_updated(self):
  out=rotator.patch(CONTROLLER,OLD,NEW)
  self.assertEqual(out.replace(NEW,OLD,1),CONTROLLER)
  self.assertEqual(out.count(GO),CONTROLLER.count(GO))
  self.assertEqual(len(out),len(CONTROLLER))
 def test_previous_binary_digest_must_match_controller(self):
  with self.assertRaises(ValueError):rotator.patch(CONTROLLER,R4FOLLOW,NEW)
  with self.assertRaises(ValueError):rotator.patch(CONTROLLER,NEW,NEW)
 def test_unknown_or_ambiguous_controller_refused(self):
  for s in (CONTROLLER.replace(f"verify_binary jacob_followup_capture {OLD}","no"),
    CONTROLLER+f"verify_binary jacob_followup_capture {OLD}\n"):
   with self.assertRaises(ValueError):rotator.patch(s,OLD,NEW)
 def test_exact_first_capture_is_preserved(self):
  self.assertIn("firstsha="+FIRST,stage)
  self.assertIn("sha256sum '$base/jacob_stream_capture'",stage)
  self.assertIn('sha "$first"',stage)
  self.assertIn(f" verify_binary jacob_stream_capture {FIRST}",CONTROLLER)
 def test_only_second_rust_digest_rotated_not_go_or_first(self):
  patched=rotator.patch(CONTROLLER,OLD,NEW)
  self.assertEqual(patched.count(FIRST),CONTROLLER.count(FIRST))
  self.assertEqual(patched.count(GO),CONTROLLER.count(GO))
  self.assertIn("JACOB_FOLLOWUP_LISTENING_READY",stage)
 def test_no_old_one_turn_log_text_prerequisites(self):
  for bad in ("JACOB_DIALOGUE_TURNS_COMPLETED=1","trial/guardian-finished",
    "trial/exit","await_marker JACOB_FOLLOWUP_LISTENING_READY 35"):
   self.assertNotIn(bad,stage)
 def test_only_stage_never_phone_live(self):
  self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',stage)
  self.assertNotIn('bash "$home/r4diag-phone.sh" --live',stage)
  self.assertIn("R4DIAG_NOGATE_NO_VOICE_RUN",stage)
 def test_remote_backups_and_archive_rollback(self):
  for anchor in ('cp -p "$ctl" "$ctl_backup"','ln "$fix" "$bin_backup"',
   'mv "$new_bin" "$fix"','mv "$new_ctl" "$ctl"',
   'trap rollback EXIT',
   'if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi'):
   self.assertIn(anchor,stage)
 def test_old_r4_and_persistent_configs_unchanged(self):
  self.assertIn('oldr4="$stage/v2-binaries-r4/jacob_followup_capture"',stage)
  self.assertNotIn("reboot",stage)
  self.assertNotIn("killall",stage)
  self.assertNotIn("systemctl disable",stage)
  self.assertIn("R4DIAG_NOGATE_ORIGINAL_R4_ELF_UNTOUCHED",stage)
 def test_new_unique_filenames_no_backup_collision_with_prior_rawdiag(self):
  self.assertIn("before-nogate-20261211",stage)
  self.assertIn("pre-nogate-20261211",stage)
  self.assertIn("nogate-20261211.new",stage)
  self.assertNotIn("before-rawdiag-20261210",stage)
 def test_controller_patcher_exact_sha_pin(self):
  self.assertIn("8119176a44b60692dad900c5b5847170a13cf28d/r4diag/patch_followup_controller_current_pin.py",stage)
  self.assertIn("a353f5b102063b5959180e7edee2d74750bcbc0c",stage)
 def test_stock_restored_and_live_binaries_tested_after_install(self):
  self.assertIn("R4DIAG_NOGATE_ALICE_STOCK_UNTOUCHED",stage)
  self.assertIn("R4DIAG_NOGATE_STAGED_READY_SEPARATE_LIVE",stage)
  self.assertIn("R4DIAG_NOGATE_CONTROLLER_SHA_PIN_INSTALLED",stage)
  self.assertIn('bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify',stage)

if __name__=="__main__":
 unittest.main()
