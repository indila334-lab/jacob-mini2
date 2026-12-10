#!/usr/bin/env python3
"""Offline regression for R4diag Go install without false legacy-R4 SHA assumption.

No physical Mini 2, cloud session, credentials or hardware modifications.
"""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
stage=(here/"install_go_controller_pinned_from_termux.sh").read_text()
spec=importlib.util.spec_from_file_location("pin",here/"patch_go_controller_current_pin.py")
pin=importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)
# Deliberately different from R4 legacy SHA: fixture reproduces user's mismatch.
CURRENT="3f"*32
LEGACY="22f826af996329618343679c28e17ba98ca73283123dd465cdfe5ede08e92af5"
NEW="1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387"
CONTROLLER=(
    "#!/bin/sh\n"
    +f" verify_binary jacob_stream_capture {'56eb3279d684bc96a8dab67cdbd59a45a18976bad3c27146c602c06f570439ad'} || die rust_digest\n"
    +f" verify_binary jacob-auto-connector-arm {CURRENT} || die go_digest\n"
    +f" verify_binary jacob_followup_capture {'d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3'} || die followup_digest\n"
    +" stock_config && stock_up || die stock_not_ready\n"
    +" echo JACOB_V2_RESTORE=stock_processes_and_config_verified\n"
)

class DynamicR4GoPin(unittest.TestCase):
    def test_bash_syntax(self):
        subprocess.run(["bash","-n",str(here/"install_go_controller_pinned_from_termux.sh")],check=True)
    def test_exact_one_sha_replaced_for_real_r4diag_when_differs_from_legacy(self):
        self.assertNotEqual(CURRENT,LEGACY)
        out=pin.patch(CONTROLLER,CURRENT,NEW)
        self.assertEqual(out.replace(NEW,CURRENT,1),CONTROLLER)
    def test_controller_safety_and_followup_remain_byte_identical(self):
        out=pin.patch(CONTROLLER,CURRENT,NEW)
        for marker in ("stock_config && stock_up", "JACOB_V2_RESTORE=stock_processes_and_config_verified",
            "verify_binary jacob_followup_capture", "verify_binary jacob_stream_capture"):
            self.assertEqual(CONTROLLER.count(marker),out.count(marker))
        self.assertEqual(len(CONTROLLER),len(out))
    def test_refuse_if_binary_sha_does_not_match_active_controller(self):
        with self.assertRaisesRegex(ValueError,"does not match"):
            pin.patch(CONTROLLER,LEGACY,NEW)
    def test_refuse_missing_or_ambiguous_controller_go_pin(self):
        for bad in (CONTROLLER.replace(f"verify_binary jacob-auto-connector-arm {CURRENT}","false"),
                    CONTROLLER+f"verify_binary jacob-auto-connector-arm {CURRENT}\n"):
            with self.assertRaises(ValueError):
                pin.patch(bad,CURRENT,NEW)
    def test_reject_invalid_sha_and_already_new(self):
        for bad in ("not-a-sha","0"*65,""):
            with self.assertRaises(ValueError):pin.patch(CONTROLLER,bad,NEW)
        with self.assertRaises(ValueError):pin.patch(CONTROLLER,CURRENT,CURRENT)
    def test_real_installer_reads_sha_from_device_without_printing_contents(self):
        self.assertIn('oldsha=$(remote "set -eu;',stage)
        self.assertIn("sha256sum '$fix' | cut -d ' ' -f 1",stage)
        self.assertIn('[[ "$oldsha" =~ ^[0-9a-f]{64}$ ]]',stage)
        self.assertIn('"$oldsha" "$newsha"',stage)
    def test_no_assumption_current_go_equals_old_r4(self):
        self.assertIn("oldsha='' # set from actual current R4diag Go",stage)
        self.assertIn("legacysha="+LEGACY,stage)
        self.assertNotIn("oldsha="+LEGACY,stage)
        self.assertIn('[ "$(sha "$oldr4")" = "$legacysha" ]',stage)
    def test_restore_guard_and_read_only_current_pin_match_before_writes(self):
        self.assertIn('bash "$home/r4diag-phone.sh" --verify',stage)
        self.assertIn("[ -f '$trial/restored' ];",stage)
        self.assertIn("[ ! -e '$trial/client.json' ]",stage)
        self.assertIn("pidof maind",stage)
        self.assertIn("pidof quasar_launcher2",stage)
        self.assertLess(stage.index('python3 "$tmp/patch.py"'),stage.index('cat > \'$new_bin\''))
    def test_stage_only_and_never_auto_live(self):
        self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',stage)
        self.assertNotIn('bash "$home/r4diag-phone.sh" --live',stage)
        self.assertIn("R4DIAG_GOPIN_NO_VOICE_RUN",stage)
    def test_atomic_swap_with_rollback_kept(self):
        for x in ('cp -p "$ctl" "$ctl_backup"','ln "$fix" "$bin_backup"',
                  'mv "$new_bin" "$fix"','mv "$new_ctl" "$ctl"',
                  "trap rollback EXIT",
                  'if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi'):
            self.assertIn(x,stage)
    def test_previous_raw_vs_vqe_probe_unchanged(self):
        self.assertIn("rawsha=d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3",stage)
        self.assertIn('[ "$(sha "$raw")" = "$rawsha" ]',stage)
        self.assertIn("R4DIAG_GOPIN_ORIGINAL_R4_GO_UNTOUCHED",stage)
    def test_no_extra_log_or_prompt_text_requirements(self):
        for x in ("JACOB_STREAM_ERROR=stream queue full", "JACOB_CONVERSATION_ERROR=launcher_failed",
                  "trial/guardian-finished","trial/exit","await_marker JACOB_FOLLOWUP_LISTENING_READY 35"):
            self.assertNotIn(x,stage)
    def test_release_pinned_sha_and_original_hash_preserved(self):
        self.assertIn("newsha="+NEW,stage)
        self.assertIn('R4DIAG_GOPIN_PUBLIC_RELEASE_SHA_AND_PATCHER_VERIFIED',stage)
        self.assertIn('R4DIAG_GOPIN_STAGED_READY_SEPARATE_LIVE',stage)
    def test_device_mutating_operations_absent_in_python_patcher(self):
        content=(here/"patch_go_controller_current_pin.py").read_text()
        for forbidden in ("subprocess","import socket","import requests","ssh","curl","reboot"):
            self.assertNotIn(forbidden,content)

if __name__=="__main__":
    unittest.main()
