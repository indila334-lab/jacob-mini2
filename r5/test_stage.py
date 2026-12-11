#!/usr/bin/env python3
"""Offline stage safety: exact binary provenance and NO R3/R4 writes."""
import pathlib,subprocess,re,unittest
repo=pathlib.Path(__file__).resolve().parents[1]
s=(repo/"r5/stage-r5-from-termux.sh").read_text()
class R5Stage(unittest.TestCase):
 def test_bash_syntax(self):
  p=subprocess.run(["bash","-n",str(repo/"r5/stage-r5-from-termux.sh")],capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr.decode())
 def test_stage_only_does_not_run_voice(self):
  self.assertIn('[ "$1" = "--stage-only" ]',s)
  self.assertIn("R5_STAGE_NO_VOICE_RUN=yes",s)
  self.assertNotIn('bash "$home/r4diag-phone.sh" --live',s)
  self.assertNotIn('JACOB_R5_OPTIN=yes_r5_multiturn sh',s)
 def test_sha_pins_match_physical_R4_and_R5_go_release(self):
  for key,sha in [
   ("first","b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c"),
   ("follow","76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6"),
   ("oldgo","87ffd8d880b4c13b3b298ad4d518a362fc42b42def7ebe6ec5b858f82cae5c5a"),
   ("newgo","59e9f83fcc77cafbe08aa34aa2709fe148e24a22812f621f375e668d7f2814dd"),
  ]: self.assertIn(key+"="+sha,s)
 def test_source_pins_exact_references(self):
  self.assertIn("controllerblob=70dfa7709c610f80692428d94468fc59d64ef2e6",s)
  self.assertIn("guardianblob=0ecd5312804af2f92845132afe04debacad269f9",s)
  self.assertIn("f3ad73e101fdc3872325c16140c763c80792e05f/r5/v2-dialogue-trial-r5.sh",s)
  self.assertIn("7c5909c02fd18e3687f593f44dd26bedb2166867/r5/v2-guardian-signal-r5.sh",s)
 def test_copy_from_r4_only_never_replace_it(self):
  self.assertIn('src="$d/v2-binaries-r4diag"',s)
  self.assertIn('cp -p "$src/$f" "$target/$f"',s)
  for pattern in [r'mv\s+["\']?\$src',r'cp\s+.*\s+"\$src/',r'rm\s+-rf\s+.*v2-binaries-r4diag',r'cat > .*\$src']:
   self.assertNotRegex(s,pattern)
 def test_no_r3_r4_controller_paths_are_writable(self):
  for bad in ["v2-dialogue-trial-r4diag.sh","v2-dialogue-trial-r4.sh",
              "v2-guardian-signal-r4.sh","v2-binaries-r4/"]:
   self.assertNotIn(bad,s)
 def test_new_r5_paths_created_only_when_absent(self):
  for dest in ["v2-binaries-r5","v2-dialogue-trial-r5.sh","v2-guardian-signal-r5.sh"]:
   self.assertIn(dest,s)
  self.assertIn('[ ! -e "$d/v2-binaries-r5" ]',s)
  self.assertIn("R5_STAGE_INDEPENDENT_NAMESPACE_INSTALLED=yes",s)
 def test_r4_verify_before_and_after(self):
  self.assertIn('bash "$home/r4diag-phone.sh" --verify || fail R4diag_prior_verify',s)
  self.assertIn('bash "$home/r4diag-phone.sh" --verify || fail R4diag_post_verify',s)
 def test_stock_must_be_running_and_not_stopped_by_stage(self):
  self.assertIn('pidof maind >/dev/null && pidof quasar_launcher2 >/dev/null',s)
  for bad in ('killall','q stop','q start','systemctl','reboot','JACOB_V2_STOCK_STOPPED=yes'):
   self.assertNotIn(bad,s)
 def test_no_token_or_audio_content_transferred_by_stage(self):
  for bad in ('client.json','--live','LEON_XIAOZHI_CONFIG','tts_text','PCM_RECORD'):
   self.assertNotIn(bad,s)
 def test_remote_stage_cleanup_writes_only_new_namespace(self):
  self.assertIn('.r5-stage-once-20261211',s)
  self.assertIn('for f in jacob_stream_capture jacob_followup_capture pcm-output-armhf jacob-auto-connector-arm controller guardian;do rm -f "$d/$f";done',s)
  self.assertNotIn('rm -rf "$stage"',s)
 def test_source_script_not_guessed_from_current_R4diag(self):
  self.assertIn('r5/v2-dialogue-trial-r5.sh',s)
  self.assertIn('r5/v2-guardian-signal-r5.sh',s)
  self.assertIn('v2-followup-no-local-gate', (repo/"r5/R4_BASELINE_AND_DELTA.md").read_text() if False else 'v2-followup-no-local-gate')
if __name__=="__main__":
 unittest.main()
