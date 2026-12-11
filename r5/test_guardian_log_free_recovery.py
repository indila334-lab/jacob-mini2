#!/usr/bin/env python3
"""Run real R5 autonomous guardian with a disposable /dev/shm trial and fake
stock process commands; no actual Mini2 access, GPIO or firmware mutation.

Prove that a BROKEN diagnostic log cannot prevent an authorized owner-loss
restoration, while guardian still requires legitimate owner and stock config.
"""
import hashlib
import os
import pathlib
import secrets
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
GUARDIAN=ROOT/"r5/v2-guardian-signal-r5.sh"
class GuardianLostLogs(unittest.TestCase):
 def setUp(self):
  self.path=pathlib.Path(tempfile.mkdtemp(prefix="r5-fixture-"))
  self.stage=pathlib.Path("/dev/shm/jacob-frontend.R5"+secrets.token_hex(5))
  self.stage.mkdir(mode=0o700)
  self.trial=self.stage/"v2-dialogue-trial-r5"
  self.trial.mkdir(mode=0o700)
  self.addCleanup(lambda:shutil.rmtree(self.path,ignore_errors=True))
  self.addCleanup(lambda:shutil.rmtree(self.stage,ignore_errors=True))
  (self.trial/"stock-stop-attempted").touch()
  stock=self.path/"stock"
  stock.mkdir()
  config=b"real stock fixture unchanged\n"
  for name in (".leon-voice-stock.cfg","quasar.cfg"):
   (stock/name).write_bytes(config)
  (stock/".leon-voice-stock.sha256").write_text(hashlib.sha256(config).hexdigest()+"\n")
  script=self.path/"q"
  script.write_text(
   "#!/bin/sh\n"
   "case \"$1\" in\n"
   " start) : > \"$R5_FIXTURE_DIR/stock-started\" ;;\n"
   " *) exit 2 ;;\n"
   "esac\n"
  )
  script.chmod(0o700)
  fakebin=self.path/"bin"
  fakebin.mkdir()
  pidof=fakebin/"pidof"
  pidof.write_text(
   "#!/bin/sh\n"
   "case \"$1\" in maind|quasar_launcher2) "
   "[ -f \"$R5_FIXTURE_DIR/stock-started\" ];; *) exit 1;; esac\n"
  )
  pidof.chmod(0o700)
  self.env=os.environ.copy()
  self.env.update(R5_FIXTURE="fixture",R5_FIXTURE_DIR=str(self.path),
                  PATH=str(fakebin)+os.pathsep+self.env.get("PATH","/usr/bin:/bin"))
 def invoke_real_guardian(self):
  # A real, disposable Linux process token proves the startup ownership
  # precondition. It then exits so the guardian correctly detects owner loss.
  owner=subprocess.Popen(["sleep","1"])
  try:
   procstat=pathlib.Path("/proc")/str(owner.pid)/"stat"
   values=procstat.read_text().split(") ",1)[1].split()
   token=values[19]
   cmd=["sh",str(GUARDIAN),"watch",str(self.trial),str(owner.pid),token,"12"]
   p=subprocess.run(cmd,env=self.env,text=True,capture_output=True,timeout=18)
   return p
  finally:
   try:owner.wait(timeout=2)
   except subprocess.TimeoutExpired: owner.terminate();owner.wait(timeout=3)
 def test_actual_guardian_starts_stock_with_directory_instead_of_qstart_log(self):
  (self.trial/"guardian-qstart.log").mkdir()
  p=self.invoke_real_guardian()
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertTrue((self.path/"stock-started").exists(),"q start was blocked by log")
  self.assertIn("GUARDIAN_STOCK_RESTORED=confirmed",(self.trial/"guardian-result").read_text())
 def test_both_qstart_and_guardian_result_unwritable_still_restore_stock(self):
  (self.trial/"guardian-qstart.log").mkdir()
  (self.trial/"guardian-result").mkdir()
  p=self.invoke_real_guardian()
  self.assertEqual(p.returncode,0,p.stdout+p.stderr)
  self.assertTrue((self.path/"stock-started").exists(),"diagnostic status file vetoed stock restart")
 def test_no_owner_loss_does_not_start_stock_just_because_logs_are_bad(self):
  (self.trial/"guardian-qstart.log").mkdir()
  owner=subprocess.Popen(["sleep","5"])
  try:
   values=(pathlib.Path("/proc")/str(owner.pid)/"stat").read_text().split(") ",1)[1].split()
   token=values[19]
   # 1s expires with live controller, guardian defers ownership.
   p=subprocess.run(["sh",str(GUARDIAN),"watch",str(self.trial),str(owner.pid),token,"1"],
                    env=self.env,text=True,capture_output=True,timeout=6)
   self.assertEqual(p.returncode,0,p.stdout+p.stderr)
   self.assertFalse((self.path/"stock-started").exists())
   self.assertIn("RECOVERY_DEFERRED_TO_LIVE_CONTROLLER",(self.trial/"guardian-result").read_text())
  finally:owner.terminate();owner.wait(timeout=3)
if __name__=="__main__":
 unittest.main()
