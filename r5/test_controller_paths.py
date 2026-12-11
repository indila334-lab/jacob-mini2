#!/usr/bin/env python3
"""R5-on-host path and timeout contract; no device access or shell side effects."""
import pathlib
import re
import subprocess
import unittest

root=pathlib.Path(__file__).resolve().parents[1]
s=(root/"r5/v2-dialogue-trial-r5.sh").read_text()
g=(root/"r5/v2-guardian-signal-r5.sh").read_text()
native=(root/"r5/device-dialogue-r5.go").read_text()
baseline=(root/"connector/device-dialogue.go").read_text()
FROZEN_FIRST="b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c"
FROZEN_SECOND="76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6"
FROZEN_GO="8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716"

class R5Isolation(unittest.TestCase):
 def test_bash_syntax(self):
  for path in ["r5/v2-dialogue-trial-r5.sh","r5/v2-guardian-signal-r5.sh"]:
   r=subprocess.run(["sh","-n",str(root/path)],capture_output=True)
   self.assertEqual(r.returncode,0,r.stderr.decode())
 def test_always_launch_exact_separate_r5_controller_in_background(self):
  self.assertIn('sh "$stage/v2-dialogue-trial-r5.sh" detached',s)
  self.assertIn('d="$stage/v2-dialogue-trial-r5"',s)
  self.assertIn('v2-guardian-signal-r5.sh',s)
  self.assertIn('watch "$d" "$$" "$owner_start" "$guardian_budget"',s)
  self.assertNotIn('watch "$d" "$" "$owner_start"',s)
  self.assertNotIn('sh "$stage/v2-dialogue-trial-r4diag.sh" detached',s)
  self.assertNotIn('sh "$stage/v2-dialogue-trial-r4.sh" detached',s)
 def test_separate_r5_binary_paths_and_optin(self):
  self.assertIn('bin_dir="$stage/v2-binaries-r5"',s)
  self.assertIn('JACOB_DIALOGUE_OPTIN=yes_r5_multiturn',s)
  self.assertIn('JACOB_R5_MAX_TURNS="$turns"',s)
  self.assertIn('JACOB_R5_OPTIN',s)
  self.assertNotIn('JACOB_DIALOGUE_OPTIN=yes_two_turns',s)
 def test_freeze_actually_successful_four_r4diag_builds(self):
  for name,sha in [
    ("jacob_stream_capture",FROZEN_FIRST),
    ("jacob_followup_capture",FROZEN_SECOND),
    ("jacob-auto-connector-arm",FROZEN_GO)]:
   self.assertIn(f"verify_binary {name} {sha}",s)
  self.assertIn('player_reference="$stage/v2-binaries-r4diag/pcm-output-armhf"',s)
  self.assertIn('verify_binary pcm-output-armhf "$player_sha"',s)
  self.assertNotIn("937407f7d34aadfa35659d7a680fc625e5893b361659918becfe7b57b4a49bf2",s)
 def test_legacy_unused_launcher_is_not_an_artificial_gate(self):
  self.assertNotIn("verify_binary launch-one-turn-armhf",s)
  for old in ("guard-selftest/done","conversation-trial-v2/restored","capture-trial/restored"):
   self.assertNotIn(old,s)
 def test_guardian_owns_only_r5_trial_not_old_traces(self):
  self.assertIn("/v2-dialogue-trial-r5)",g)
  for bad in ("/v2-dialogue-trial-r4","/v2-live-trial", "systemctl"):
   self.assertNotIn(bad,g)
  self.assertIn('same "$pid" "$token"',g)
  self.assertIn("GUARDIAN_STOCK_RESTORED=confirmed",g)
  self.assertIn('"$q" start',g)
  self.assertIn('guardian-restore-lock',g)
  self.assertIn('RECOVERY_DEFERRED_TO_LIVE_CONTROLLER',g)
 def test_go_shell_guardian_budgets_are_consistent(self):
  self.assertIn('go_budget=$((125 * turns + 50))',s)
  self.assertIn('controller_budget=$((go_budget + 30))',s)
  self.assertIn('guardian_budget=$((go_budget + 120))',s)
  self.assertIn('[ "$budget" -le 2700 ]',g)
  self.assertLessEqual(125*16+50+120,2700)
  self.assertGreater(125*3+50+30,160)
 def test_max_turns_16_explicit_error_before_device(self):
  self.assertIn('expected=1..16',s)
  self.assertIn('r5TurnCount(raw string)',native)
  self.assertIn('return 0,fmt.Errorf("R5_SOFT_MAX_TURNS_INVALID',native)
 def test_weak_three_turn_result_is_warning_not_device_block(self):
  self.assertIn('JACOB_R5_THREE_TURN_ACCEPTANCE=not_reached',s)
  self.assertIn('JACOB_R5_THREE_TURN_ACCEPTANCE=pass',s)
  self.assertIn('JACOB_R5_THREE_TURN_ACCEPTANCE=unconfirmed',s)
  self.assertIn('JACOB_R5_GO_RESULT=exit_zero',s)
  self.assertNotIn('R5_HARD_MISSING_COMPLETED_TURNS',s)
  self.assertNotIn('R5_HARD_INVALID_COMPLETED_TURNS',s)
  self.assertIn('R5_GO_EXIT_NONZERO_actual_',s)
  self.assertIn('report_completed_turns "$d/controller.log" "$turns" || :',s)
 def test_guard_stock_and_owner_cleanup_required(self):
  for m in ['stock_up()','stock_down()','stock_config()','restore()',
    'trap restore EXIT','identity "$1"','JACOB_V2_RESTORE=stock_processes_and_config_verified',
    'JACOB_V2_STOCK_STOPPED=yes','gpio414/value']:
   self.assertIn(m,s)
 def test_no_r4_source_or_script_overwrite(self):
  for m in ['> "$stage/v2-dialogue-trial-r4diag.sh"',
            'mv "$stage/v2-binaries-r4diag"',
            'rm -rf "$stage/v2-binaries-r4diag"',
            'sh "$stage/v2-dialogue-trial-r4diag.sh" detached']:
   self.assertNotIn(m,s)
  self.assertIn("deviceDialogueMaxTurns=2",baseline)
 def test_no_false_backend_or_platform_block_error(self):
  self.assertNotIn("GITHUB_403",s)
  self.assertNotIn("OPENAI_BLOCKED",s)
  self.assertIn('R5_SOFT_CONVERSATION_DEADLINE_actual_',s)
if __name__=="__main__":
 unittest.main()
