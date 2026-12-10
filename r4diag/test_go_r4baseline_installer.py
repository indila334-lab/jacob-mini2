#!/usr/bin/env python3
"""R2/R3/R4 baseline installer: offline checks, no device or secret access."""
from pathlib import Path
import importlib.util
import subprocess
import unittest

here=Path(__file__).parent
script=(here/"install_go_r4baseline_from_termux.sh").read_text()
spec=importlib.util.spec_from_file_location("p",here/"patch_go_r4baseline_digest.py")
patcher=importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)
NEW="1cbebd6cf60cdfb9da0b4391da690d90bf3cff2e8be850cb97bc36fd61c0e387"
CONTROLLER=(
    "#!/bin/sh\n"
    +patcher.LINE+"\n"
    +f"verify_binary jacob_followup_capture {patcher.FOLLOWUP}\n"
    +"stock_config && stock_up\n"
    +"say JACOB_V2_RESTORE=stock_processes_and_config_verified\n"
)

class R4Baseline(unittest.TestCase):
    def test_syntax(self):
        subprocess.run(["bash","-n",str(here/"install_go_r4baseline_from_termux.sh")],check=True)
    def test_owner_only_stage_no_voice_execution(self):
        self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]',script)
        self.assertNotIn('bash "$home/r4diag-phone.sh" --live',script)
        self.assertIn("R4DIAG_GOBASE_NO_VOICE_RUN",script)
    def test_binaries_pinned_old_and_new(self):
        for v in ("oldsha="+patcher.OLD,"legacysha="+patcher.OLD,
                  "rawsha="+patcher.FOLLOWUP,"newsha="+NEW):
            self.assertIn(v,script)
        self.assertIn("v2-dialogue-connector-earlyrelease-20261211/jacob-auto-connector-arm",script)
    def test_only_prior_restored_not_prior_error_messages(self):
        self.assertIn("[ -f '$trial/restored' ];",script)
        self.assertIn('[ -f "$trial/restored" ] &&',script)
        for extra in ("grep -Fxq 'JACOB_CONVERSATION_ERROR=launcher_failed'",
                      "grep -Fxq 'JACOB_STREAM_ERROR=stream queue full'",
                      "grep -Fxq 'JACOB_V2_RESTORE=stock_processes_and_config_verified'",
                      "trial/guardian-finished","trial/exit"):
            self.assertNotIn(extra,script)
    def test_same_baseline_stock_and_armed_guardian(self):
        for needed in ("pidof maind","pidof quasar_launcher2",
                       "[ -f '$guard' ]", "sh -n '$guard'",
                       "[ ! -e '$trial/client.json' ]",
                       'bash "$home/r4diag-phone.sh" --verify'):
            self.assertIn(needed,script)
    def test_removed_new_phone_text_gate(self):
        self.assertNotIn("grep -Fq 'await_marker JACOB_FOLLOWUP_LISTENING_READY",script)
        self.assertNotIn("phone_not_ready_release",script)
    def test_patcher_only_one_exact_sha_replaced(self):
        out=patcher.patch(CONTROLLER,NEW)
        self.assertEqual(out.replace(NEW,patcher.OLD),CONTROLLER)
    def test_controller_guard_revisions_not_a_second_preflight(self):
        revised=CONTROLLER.replace("stock_config && stock_up","stock_up && stock_config")
        revised=revised.replace("say JACOB_V2_RESTORE=stock_processes_and_config_verified",
                                "say JACOB_V2_RESTORE=confirmed")
        self.assertEqual(patcher.patch(revised,NEW).replace(NEW,patcher.OLD),revised)
    def test_old_sha_ambiguity_fails_closed(self):
        for bad in (CONTROLLER.replace(patcher.LINE,"BAD"),CONTROLLER+patcher.LINE):
            with self.assertRaises(ValueError):patcher.patch(bad,NEW)
        for badsha in (patcher.OLD,"abce","0"*65):
            with self.assertRaises(ValueError):patcher.patch(CONTROLLER,badsha)
    def test_original_r4_go_and_raw_probe_preserved(self):
        self.assertEqual(script.count('[ "$(sha "$raw")" = "$rawsha" ]'),2)
        self.assertEqual(script.count('[ "$(sha "$oldr4")" = "$legacysha" ]'),2)
        self.assertIn('oldr4="$stage/v2-binaries-r4/jacob-auto-connector-arm"',script)
    def test_old_trial_archived_and_recoverable(self):
        for v in ('cp -p "$ctl" "$ctl_backup"','ln "$fix" "$bin_backup"',
                  'mv "$new_bin" "$fix"','mv "$new_ctl" "$ctl"',
                  'trap rollback EXIT',
                  'if [ -d "$saved" ] && [ ! -e "$trial" ]; then mv "$saved" "$trial" || true; fi'):
            self.assertIn(v,script)
        self.assertIn("R4DIAG_GOBASE_OLD_ONE_TURN_ARCHIVED",script)
    def test_no_service_change_or_unexpected_scope(self):
        for token in ("systemctl disable","reboot","quasar.cfg >",
                      "-----BEGIN OPENSSH PRIVATE KEY-----","github_pat_"):
            self.assertNotIn(token,script)
        self.assertIn("R4DIAG_GOBASE_STAGED_READY_SEPARATE_LIVE",script)

if __name__=="__main__":
    unittest.main()
