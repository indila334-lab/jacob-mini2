#!/usr/bin/env python3
"""Offline, non-network, non-device checks for isolated R4diag raw/VQE stage."""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).resolve().parent
installer=(here/"install_rawlevel_diag_from_termux.sh").read_text()
patcher=(here/"patch_followup_digest_rawdiag.py").read_text()
CURRENT="c2630d446f5afde6d3701fce6b923f39484ba2c12073a1928fc5ab3cd9667f5b"
LEGACY="4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e"
NEW="d31f1bc0050df2bb74435a69d378f35a04fcce8b89e35ddd2097ccf3d8a478b3"

class Stage(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["bash","-n",str(here/"install_rawlevel_diag_from_termux.sh")],check=True)
    def test_stage_only_flag(self):
        self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',installer)
        self.assertNotIn('bash "$home/r4diag-phone.sh" --live',installer)
    def test_separate_current_legacy_new_shas(self):
        self.assertIn("oldsha="+CURRENT,installer)
        self.assertIn("legacysha="+LEGACY,installer)
        self.assertIn("newsha="+NEW,installer)
        self.assertEqual(installer.count('[ "$(sha "$oldr4")" = "$legacysha" ]'),2)
    def test_pinned_public_release(self):
        self.assertIn("v2-followup-rawlevel-diag-20261210/jacob_followup_capture",installer)
        self.assertIn("fe8446fb97193ec86ea2698169f5d634d5455f53",installer)
        self.assertIn("d26fd342b2aa2154face183ac3b2f6a50ba2bc70",installer)
    def test_previous_restore_receipt_and_stock_guard(self):
        self.assertIn("JACOB_V2_RESTORE=stock_processes_and_config_verified",installer)
        self.assertNotIn("grep -Fxq 'JACOB_V2_RESTORE=confirmed'",installer)
        self.assertIn("pidof maind",installer)
        self.assertIn("pidof quasar_launcher2",installer)
    def test_trial_archive_and_backup_are_new_distinct_paths(self):
        self.assertIn("v2-dialogue-trial-r4diag.pre-rawdiag-20261210",installer)
        self.assertIn(".before-rawdiag-20261210",installer)
        self.assertIn(".rawdiag-20261210.new",installer)
        self.assertNotIn("first-voice-20261210",installer)
    def test_backup_atomic_and_rollback(self):
        self.assertIn('cp -p "$ctl" "$ctl_backup"',installer)
        self.assertIn('ln "$fix" "$bin_backup"',installer)
        self.assertIn('mv "$new_bin" "$fix"',installer)
        self.assertIn('mv "$new_ctl" "$ctl"',installer)
        self.assertIn("trap rollback EXIT",installer)
    def test_phone_kept_on_current_ready_release(self):
        self.assertIn("await_marker JACOB_FOLLOWUP_LISTENING_READY 35; then",installer)
        self.assertIn("phone_not_ready_release",installer)
        self.assertNotIn("R4DIAG_RAWDIAG_PHONE_PROMPT_READY_ONLY_INSTALLED",installer)
        self.assertNotIn("patched-phone",installer)
        self.assertIn('bash "$home/r4diag-phone.sh" --verify',installer)
    def test_patcher_only_current_pin_changes(self):
        spec=importlib.util.spec_from_file_location("rawpatch",here/"patch_followup_digest_rawdiag.py")
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        src="\n".join(module.MUST)+(f"\n{module.ANCHOR}{CURRENT}\n")
        out=module.patch(src,NEW)
        self.assertEqual(out.replace(NEW,CURRENT),src)
        with self.assertRaises(ValueError):module.patch(src,CURRENT)
        with self.assertRaises(ValueError):module.patch(src.replace(CURRENT,LEGACY),NEW)
    def test_pinned_no_secrets(self):
        for needle in ("-----BEGIN OPENSSH PRIVATE KEY-----","github_pat_","sk-proj-"):
            self.assertNotIn(needle,installer)
        self.assertIn("R4DIAG_RAWDIAG_NO_VOICE_RUN",installer)
if __name__=="__main__":
    unittest.main()
