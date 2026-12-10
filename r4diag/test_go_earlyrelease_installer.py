#!/usr/bin/env python3
"""Offline SHA-locked regression checks for Go-only R4diag staging.

No device, network, SSH connection, secrets, live turn or audio involved.
"""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
script=(here/"install_go_earlyrelease_from_termux.sh").read_text()
spec=importlib.util.spec_from_file_location("earlypatch",here/"patch_go_earlyrelease_digest.py")
patcher=importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)
OLD=patcher.OLD
NEW="1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387"
RAW=patcher.FOLLOWUP
CONTROLLER="\n".join(patcher.REQUIRED+[patcher.LINE])+"\n"

class Stage(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["bash","-n",str(here/"install_go_earlyrelease_from_termux.sh")],check=True)
    def test_explicit_stage_only_no_live(self):
        self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',script)
        self.assertNotIn('bash "$home/r4diag-phone.sh" --live',script)
        self.assertIn("R4DIAG_GOEARLY_NO_VOICE_RUN",script)
    def test_pins_old_new_and_separate_raw_followup(self):
        for marker in ["oldsha="+OLD,"legacysha="+OLD,"newsha="+NEW,"rawsha="+RAW]:
            self.assertIn(marker,script)
        self.assertIn("v2-dialogue-connector-earlyrelease-20261211/jacob-auto-connector-arm",script)
        self.assertIn("1a4864b60012802219b2cc98550393b4b5b0f05d",script)
    def test_go_only_diff_is_one_exact_line(self):
        updated=patcher.patch(CONTROLLER,NEW)
        self.assertEqual(updated.replace(NEW,OLD,1),CONTROLLER)
        self.assertEqual(CONTROLLER.count(patcher.LINE),1)
    def test_unknown_controller_and_previous_go_sha_refused(self):
        for bad in [CONTROLLER.replace(patcher.LINE,"unknown"),CONTROLLER+patcher.LINE,
            CONTROLLER.replace(f"verify_binary jacob_followup_capture {RAW}","no followup pin")]:
            with self.assertRaises(ValueError):patcher.patch(bad,NEW)
    def test_invalid_new_sha_refused(self):
        for digest in [OLD, "not-digest", "0"*16]:
            with self.assertRaises(ValueError):patcher.patch(CONTROLLER,digest)
    def test_preserve_old_r4_and_rawdiag_sha_before_and_after(self):
        self.assertIn('oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"',script)
        self.assertIn('raw="$stage/v2-binaries-r4diag/jacob_followup_capture"',script)
        self.assertEqual(script.count('[ "$(sha "$raw")" = "$rawsha" ]'),2)
        self.assertEqual(script.count('[ "$(sha "$oldr4")" = "$legacysha" ]'),2)
    def test_preserve_phone_ready_and_stock_restore(self):
        self.assertIn("await_marker JACOB_FOLLOWUP_LISTENING_READY 35; then",script)
        self.assertIn("JACOB_V2_RESTORE=stock_processes_and_config_verified",script)
        self.assertIn("pidof maind",script)
        self.assertIn("pidof quasar_launcher2",script)
        self.assertIn('bash "$home/r4diag-phone.sh" --verify',script)
        self.assertIn("R4DIAG_GOEARLY_ALICE_STOCK_UNTOUCHED",script)
    def test_prior_actual_failure_receipt_required(self):
        self.assertIn("JACOB_CONVERSATION_ERROR=launcher_failed",script)
        self.assertIn("JACOB_STREAM_ERROR=stream queue full",script)
        self.assertNotIn("JACOB_DIALOGUE_TURNS_COMPLETED=1",script)
        self.assertIn("pre-goearly-20261211",script)
    def test_backups_and_atomic_remote_swap(self):
        for k in ('cp -p "$ctl" "$ctl_backup"','ln "$fix" "$bin_backup"',
            'mv "$new_bin" "$fix"','mv "$new_ctl" "$ctl"',
            'trap rollback EXIT','R4DIAG_GOEARLY_OLD_ONE_TURN_ARCHIVED'):
            self.assertIn(k,script)
        self.assertIn('if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi',script)
        self.assertIn(".before-goearly-20261211",script)
        self.assertIn(".goearly-20261211.new",script)
        self.assertNotIn(".before-rawdiag-20261210",script)
    def test_no_keys_credentials_or_unrequested_system_changes(self):
        for bad in ("github_pat_","-----BEGIN OPENSSH PRIVATE KEY-----",
            "systemctl disable","reboot", "quasar.cfg >"):
            self.assertNotIn(bad,script)
        self.assertIn("R4DIAG_GOEARLY_STAGED_READY_SEPARATE_LIVE",script)

if __name__=="__main__":
    unittest.main()
