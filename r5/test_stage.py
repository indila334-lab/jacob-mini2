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
   ("newgo","8e0cd2527d0f9235b3fcc92f13132c9f4a957434f86f959e0fbb50ee73400716"),
  ]: self.assertIn(key+"="+sha,s)
 def test_source_pins_exact_references(self):
  self.assertIn("controllerblob=c28c89bfce40eba74d32d3ac672869aa1346882d",s)
  self.assertIn("guardianblob=845cc20f89f994b5ed42af686bb8e8bea1297fbc",s)
  self.assertIn("c2594cf1b8527e0f3187575a16a269b214e93956/r5/v2-dialogue-trial-r5.sh",s)
  self.assertIn("1c09b5e29c4c3bad67d94eafda59b37fd5c68b21/r5/v2-guardian-signal-r5.sh",s)
 def test_immutable_authorized_go_artifact_parts_verified_before_ssh(self):
  self.assertIn("8cc27466a09324403c79e4316777e2ad09097e71/r5/binaries/20261211-ready/go.gz.part$part",s)
  self.assertIn('for ((i=0;i<17;i++))',s)
  self.assertIn('compressedsha=0f21d5295ae1f488f1acab8818959bf774bcb2cded7597401de00a7b2e9de388',s)
  self.assertIn('gzip -dc "$work/go.gz" > "$work/go"',s)
  self.assertIn('R5_STAGE_PUBLIC_BINARY_PARTS_SHA_VERIFIED=yes',s)
  self.assertNotIn('releases/download/v2-dialogue-connector-r5-multiturn-20261211',s)
 def test_copy_from_r4_only_never_replace_it(self):
  self.assertIn('src="$d/v2-binaries-r4diag"',s)
  self.assertIn('cp -p "$src/$f" "$target/$f"',s)
  for pattern in [r'mv\s+["\']?\$src',r'rm\s+-rf\s+.*v2-binaries-r4diag',r'cat > .*\$src']:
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
  self.assertIn('if [ "$committed" = no ];then cleanup_remote;fi',s)
if __name__=="__main__":
 unittest.main()
