#!/usr/bin/env python3
"""Actual client.json mode probe fixture; host only, synthetic data and fake pidof."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import uuid

HERE=Path(__file__).resolve().parent
PROBE=HERE/"config-rootcause-readonly.sh"

def main():
    subprocess.run(["sh","-n",str(PROBE)],check=True)
    stage=Path("/dev/shm")/("jacob-frontend."+uuid.uuid4().hex[:12])
    stage.mkdir(mode=0o700)
    try:
        trial=stage/"v2-dialogue-trial-r4diag"
        trial.mkdir(mode=0o700)
        (trial/"controller.log").write_text("JACOB_CONVERSATION_ERROR=config_permissions\n")
        config=trial/"client.json"
        config.write_text("{}\n")  # not a real token
        with tempfile.TemporaryDirectory(prefix="r4diag-fake-pidof-") as tmp:
            fake=Path(tmp)/"pidof"
            fake.write_text("#!/bin/sh\ncase \"$1\" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n")
            fake.chmod(0o700)
            env=os.environ.copy()
            env["PATH"]=tmp+os.pathsep+env["PATH"]
            env["LC_ALL"]="C"
            config.chmod(0o600)
            p=subprocess.run(["sh",str(PROBE),str(stage)],env=env,capture_output=True,text=True,timeout=8)
            assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
            assert "R4DIAG_ACTUAL_CLIENT_MODE=-rw-------" in p.stdout,p.stdout
            assert "R4DIAG_ACTUAL_PRIVATE_CONFIG_CHECK=PASS" in p.stdout,p.stdout
            assert "R4DIAG_STOCK_UP=yes" in p.stdout,p.stdout
            assert "R4DIAG_STOCK_STOP_ATTEMPTED=no" in p.stdout,p.stdout
            assert "R4DIAG_READONLY_INSPECTION_COMPLETED" in p.stdout,p.stdout
            assert "{}" not in p.stdout,p.stdout
            print("R4DIAG_ACTUAL_MODE_600_PASS")
            config.chmod(0o644)
            p=subprocess.run(["sh",str(PROBE),str(stage)],env=env,capture_output=True,text=True,timeout=8)
            assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
            assert "R4DIAG_ACTUAL_CLIENT_MODE=-rw-r--r--" in p.stdout,p.stdout
            assert "R4DIAG_ACTUAL_PRIVATE_CONFIG_CHECK=FAIL" in p.stdout,p.stdout
            assert "R4DIAG_READONLY_INSPECTION_COMPLETED" in p.stdout,p.stdout
            print("R4DIAG_ACTUAL_MODE_644_FAIL_CLOSED_PASS")
            p=subprocess.run(["sh",str(PROBE),"/dev/shm/jacob-frontend.invalid_name"],
                             env=env,capture_output=True,text=True,timeout=8)
            assert p.returncode==2,(p.returncode,p.stdout,p.stderr)
            print("R4DIAG_INVALID_STAGE_REJECTED_PASS")
            assert config.stat().st_mode & 0o777==0o644
            assert not (trial/"stock-stop-attempted").exists()
            print("R4DIAG_NO_CONFIG_MUTATION_OR_STOCK_STOP_PASS")
    finally:
        shutil.rmtree(stage,ignore_errors=True)
    print("R4DIAG_ACTUAL_CLIENT_FIXTURES_4_OF_4_PASS")

if __name__=="__main__":
    main()
