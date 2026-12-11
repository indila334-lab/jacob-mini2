#!/usr/bin/env python3
"""Read-only validation of future OWNER-initiated R5 phone runner."""
import pathlib,subprocess,unittest
repo=pathlib.Path(__file__).resolve().parents[1]
s=(repo/"r5/run-r5-from-termux.sh").read_text()
class R5PhoneRunner(unittest.TestCase):
 def test_bash_syntax(self):
  p=subprocess.run(["bash","-n",str(repo/"r5/run-r5-from-termux.sh")],capture_output=True)
  self.assertEqual(p.returncode,0,p.stderr.decode())
 def test_three_turns_are_explicit_and_never_implicit(self):
  self.assertIn('[ "$1" = "--three-live-turns" ]',s)
  self.assertIn('JACOB_R5_TURNS=3',s)
  self.assertIn('JACOB_R5_OPTIN=yes_r5_multiturn',s)
 def test_uses_separate_r5_controller_and_state(self):
  self.assertIn('v2-dialogue-trial-r5.sh',s)
  self.assertIn('trial="$stage/v2-dialogue-trial-r5"',s)
  self.assertNotIn('sh "$stage/v2-dialogue-trial-r4diag.sh" launch',s)
 def test_uses_three_exact_proven_r4_diagnostic_source_hashes(self):
  for digest in (
   "b66d670740ef6d252c870902b599babab2630058b1365b80385b6c223fb9b57c",
   "76244322abcada4d078c9afbad1f0cf154607c84f4fefb23c133c86fd322a7d6",
   "59e9f83fcc77cafbe08aa34aa2709fe148e24a22812f621f375e668d7f2814dd"):
   self.assertIn(digest,s)
 def test_each_next_question_requires_own_turn_and_ready(self):
  self.assertIn('readiness 1 JACOB_STREAM_ARMED',s)
  self.assertIn('readiness 2 JACOB_FOLLOWUP_LISTENING_READY',s)
  self.assertIn('readiness 3 JACOB_FOLLOWUP_LISTENING_READY',s)
  self.assertIn('$0=="JACOB_DIALOGUE_TURN="t { armed=1;next }',s)
  self.assertIn('armed && $0==m {found=1;exit}',s)
 def test_no_secret_telemetry_or_persistent_copy(self):
  self.assertIn('os.O_EXCL,0o600',s)
  self.assertIn('rm -f "$tmp/client.json"',s)
  self.assertNotIn('cat "$tmp/client.json"',s)
  self.assertNotIn('echo "$token"',s)
  self.assertNotIn('github.com/indila334-lab/leon-evolution-lab',s)
 def test_does_not_modify_stock_or_r4_directly(self):
  for bad in ("quasar/q","killall","reboot","systemctl","v2-binaries-r4/",
              "v2-dialogue-trial-r4.sh", 'rm -rf "$stage"'):
   self.assertNotIn(bad,s)
 def test_stock_restoration_is_observable(self):
  self.assertIn('--verify || fail R4diag_prior_verify',s)
  self.assertIn("R5_trial_or_stock_restoration_failed",s)
  self.assertIn("R5_PHYSICAL_RESULT_PRINTED_CHECK_THREE_REPLIES_AND_RESTORE",s)
 def test_credentials_not_generated_or_fabricated(self):
  self.assertIn('xiaozhi_test.json',s)
  self.assertIn('xiaozhi_response.json',s)
  self.assertIn('url.scheme!="wss"',s)
  self.assertIn('R5_LOCAL_XIAOZHI_CREDENTIAL_SOURCES_NOT_FOUND_OR_INVALID',s)
if __name__=="__main__":
 unittest.main()
