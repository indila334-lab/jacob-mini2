#!/usr/bin/env python3
"""Actually execute the checked-in R5 launch branch with only OS fakes.

The Mini 2's ALSA/GPIO/stock preflight is simulated, never modified. The
actual launch shell/redirection/setsid/armed-state branch is NOT rewritten.
"""
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
CONTROLLER=(ROOT/"r5/v2-dialogue-trial-r5.sh").read_text()
START=" launch)\n"
END="\n  ;;\n detached)"
assert CONTROLLER.count(START)==1 and CONTROLLER.count(END)==1
LAUNCH=CONTROLLER.split(START,1)[1].split(END,1)[0]

def simulate_launch(log_is_directory=False, arm=True):
 with tempfile.TemporaryDirectory(prefix="r5-no-log-start-") as tmp:
  stage=pathlib.Path(tmp)
  stub=stage/"v2-dialogue-trial-r5.sh"
  if arm:
   stub.write_text(
    "#!/bin/sh\n"
    "[ \"$1\" = detached ] || exit 17\n"
    ": > \"$2/v2-dialogue-trial-r5/armed\"\n"
    ": > \"$2/v2-dialogue-trial-r5/exit\"\n"
   )
  else:
   stub.write_text("#!/bin/sh\n: > \"$2/v2-dialogue-trial-r5/exit\"\nexit 12\n")
  stub.chmod(0o700)
  harness=r'''set -eu
stage=$1
d="$stage/v2-dialogue-trial-r5"
turns=3
JACOB_R5_OPTIN=yes_r5_multiturn
export JACOB_R5_OPTIN
say(){ printf '%s\n' "$*"; }
die(){ say "JACOB_CONVERSATION_ERROR=$1"; exit 1; }
preflight(){ :; }
private_config(){ :; }
mkdir(){
  command mkdir "$@"
  if [ "$1" = "$d" ] && [ "$FAKE_BAD_LOG" = yes ];then
    command mkdir "$d/controller.log"
  fi
}
case launch in
 launch)
''' + LAUNCH + r'''
 ;;
esac
'''
  env=os.environ.copy()
  env["FAKE_BAD_LOG"]="yes" if log_is_directory else "no"
  proc=subprocess.run(["sh","-c",harness,"r5-fixture",str(stage)],
                      input='{"fixture":true}\n',text=True,
                      capture_output=True,env=env,timeout=12)
  return proc

class R5LaunchLostLog(unittest.TestCase):
 def test_normal_controller_start_keeps_original_launch(self):
  p=simulate_launch(log_is_directory=False,arm=True)
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertIn("JACOB_V2_CONTROLLER=detached",p.stdout)
  self.assertNotIn("controller_log_unwritable",p.stdout)
 def test_unopenable_log_directory_does_not_veto_process_arm(self):
  p=simulate_launch(log_is_directory=True,arm=True)
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertIn("JACOB_R5_DIAGNOSTIC=unavailable reason=controller_log_unwritable",p.stdout)
  self.assertIn("JACOB_V2_CONTROLLER=detached",p.stdout)
  self.assertNotIn("JACOB_CONVERSATION_ERROR=",p.stdout)
 def test_real_controller_failure_not_hidden_by_unavailable_log(self):
  p=simulate_launch(log_is_directory=True,arm=False)
  self.assertNotEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertIn("controller_log_unwritable",p.stdout)
  self.assertIn("R5_CONTROLLER_EXITED_BEFORE_ARMED actual=exit_receipt expected=armed",p.stdout)
  self.assertNotIn("JACOB_V2_CONTROLLER=detached",p.stdout)
 def test_launch_is_observer_only_and_not_soft_success(self):
  self.assertIn('controller_log_target=/dev/null',LAUNCH)
  self.assertIn('nohup setsid sh "$stage/v2-dialogue-trial-r5.sh" detached',LAUNCH)
  self.assertIn('[ ! -f "$d/armed" ]',LAUNCH)
  self.assertIn('R5_CONTROLLER_NOT_ARMED actual=missing expected=armed',LAUNCH)
  self.assertNotIn('die controller_log_unwritable',LAUNCH)
if __name__=="__main__":
 unittest.main()
