#!/usr/bin/env python3
"""Exercise the actual read-only shell probe with fake stock and dummy config."""
from pathlib import Path
import os, shutil, subprocess, tempfile, uuid
PROBE=Path(__file__).with_name("controller-lifecycle-probe.sh")

def main():
 subprocess.run(["sh","-n",str(PROBE)],check=True)
 root=Path("/dev/shm")/("jacob-frontend."+uuid.uuid4().hex[:12])
 trial=root/"v2-dialogue-trial-r4diag"
 trial.mkdir(parents=True,mode=0o700)
 try:
  ctl=root/"v2-dialogue-trial-r4diag.sh"
  ctl.write_text('#!/bin/sh\nstage=$2\nd="$stage/v2-dialogue-trial-r4diag"\n')
  (trial/"controller.log").write_text("JACOB_CONVERSATION_ERROR=config_permissions\n")
  client=trial/"client.json"
  client.write_text("test data that must not appear in output\n")
  with tempfile.TemporaryDirectory(prefix="r4diag-fake-pidof-") as temp:
   fake=Path(temp)/"pidof"
   fake.write_text("#!/bin/sh\ncase \"$1\" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n")
   fake.chmod(0o700)
   env=os.environ.copy()
   env["PATH"]=temp+os.pathsep+env["PATH"]
   env["LC_ALL"]="C"
   client.chmod(0o600)
   r=subprocess.run(["sh",str(PROBE),str(root)],env=env,capture_output=True,text=True,timeout=8)
   assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
   assert "R4DIAG_LIFECYCLE_REAL_CLIENT_IN_SETSID=PASS" in r.stdout,r.stdout
   assert "R4DIAG_LIFECYCLE_CONFIG_FAIL_IN_LOG=yes" in r.stdout,r.stdout
   assert "R4DIAG_LIFECYCLE_STOP_MARKER=absent" in r.stdout,r.stdout
   assert "test data that must not appear" not in r.stdout
   print("R4DIAG_LIFECYCLE_REAL_600_DETACHED_PASS")
   client.chmod(0o644)
   r=subprocess.run(["sh",str(PROBE),str(root)],env=env,capture_output=True,text=True,timeout=8)
   assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
   assert "R4DIAG_LIFECYCLE_REAL_CLIENT_IN_SETSID=FAIL" in r.stdout,r.stdout
   print("R4DIAG_LIFECYCLE_REAL_644_DETACHED_FAIL_CLOSED_PASS")
   r=subprocess.run(["sh",str(PROBE),"/dev/shm/jacob-frontend.bad!"],
                    env=env,capture_output=True,text=True,timeout=8)
   assert r.returncode==2,(r.returncode,r.stdout,r.stderr)
   print("R4DIAG_LIFECYCLE_INVALID_STAGE_REJECTED_PASS")
   assert client.stat().st_mode & 0o777==0o644
   assert not (trial/"stock-stop-attempted").exists()
   print("R4DIAG_LIFECYCLE_NO_STOCK_OR_CONFIG_MUTATION_PASS")
 finally:
  shutil.rmtree(root,ignore_errors=True)
 print("R4DIAG_LIFECYCLE_FIXTURES_4_OF_4_PASS")
if __name__=="__main__":main()
