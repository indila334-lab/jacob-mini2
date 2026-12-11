#!/usr/bin/env python3
"""Synthetic full chain: actual R5 launch shell -> per-turn markers -> phone
remote heredoc -> actual R5 status. No ALSA or stock touches, no claims of
physical speech or physical restoration.
"""
import os
import pathlib
import subprocess
import tempfile
import unittest
from r5.test_unavailable_log_start import LAUNCH
from r5.test_phone_ready_runtime import check
from r5.test_diagnostic_runtime import simulate_status

class R5NoLogChain(unittest.TestCase):
 def test_unavailable_controller_log_does_not_block_arm_prompts_or_restoration_receipt(self):
  with tempfile.TemporaryDirectory(prefix="r5-ready-chain-") as tmp:
   stage=pathlib.Path(tmp)
   trial=stage/"v2-dialogue-trial-r5"
   (stage/"v2-dialogue-trial-r5.sh").write_text(
    "#!/bin/sh\n"
    "d=\"$2/v2-dialogue-trial-r5\"\n"
    ": > \"$d/armed\"\n"
    "for turn in 1 2 3;do : > \"$d/ready-turn-$turn\";done\n"
    ": > \"$d/restored\"\n"
    "printf '0\\n' > \"$d/exit\"\n")
   src=r'''set -eu
stage=$1
d="$stage/v2-dialogue-trial-r5"
turns=3
JACOB_R5_OPTIN=yes_r5_multiturn
say(){ printf '%s\n' "$*"; }
die(){ say "JACOB_CONVERSATION_ERROR=$1";exit 1; }
preflight(){ :; }
private_config(){ :; }
mkdir(){ command mkdir "$@"; if [ "$1" = "$d" ];then command mkdir "$d/controller.log";fi; }
case launch in launch)
'''+LAUNCH+r'''
 ;;
esac
'''
   p=subprocess.run(["sh","-c",src,"r5-fixture",str(stage)],
                    input='{"fixture":true}\n',text=True,capture_output=True,timeout=12)
   self.assertEqual(p.returncode,0,p.stdout+p.stderr)
   self.assertIn("reason=controller_log_unwritable",p.stdout)
   self.assertIn("JACOB_V2_CONTROLLER=detached",p.stdout)
   self.assertTrue((trial/"controller.log").is_dir())
   for turn in (1,2,3):
    self.assertEqual(check(trial,turn)[:2],(0,"READY"))
   s=simulate_status(trial)
   self.assertEqual(s.returncode,0,s.stdout+s.stderr)
   self.assertIn("JACOB_V2_RESTORE=confirmed",s.stdout)
   self.assertIn("JACOB_V2_TRIAL_COMPLETE",s.stdout)
   self.assertIn("JACOB_R5_DIAGNOSTIC=unavailable",s.stdout)
 def test_phone_cannot_fabricate_ready_from_missing_marker(self):
  with tempfile.TemporaryDirectory(prefix="r5-empty-chain-") as tmp:
   trial=pathlib.Path(tmp)/"v2-dialogue-trial-r5"
   trial.mkdir()
   (trial/"controller.log").mkdir()
   for turn in (1,2,3):
    self.assertEqual(check(trial,turn)[:2],(0,"WAITING"))
if __name__=="__main__":
 unittest.main()
