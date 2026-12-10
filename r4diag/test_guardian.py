#!/usr/bin/env python3
"""Host-only R4diag rescue guardian fixture; no real Alice, no device SSH."""
from pathlib import Path
import os, shutil, subprocess, tempfile, time, uuid

SRC=Path(__file__).with_name("guardian-auto-restore.sh")

def read_owner_ticks(pid):
    s=Path(f"/proc/{pid}/stat").read_text()
    return s.rsplit(") ",1)[1].split()[19]

def run_case(name, *, owner_lost=False, stock_initial=False, bad_config=False, finished=False, timeout=False):
    unique="T"+uuid.uuid4().hex[:12]
    stage=Path("/dev/shm")/f"jacob-frontend.{unique}"/"v2-dialogue-trial-r4diag"
    stage.mkdir(parents=True,mode=0o700)
    try:
        with tempfile.TemporaryDirectory(prefix="r4diag-fixture-") as dn:
            fixture=Path(dn)
            stock=fixture/"stock";stock.mkdir()
            (stock/".leon-voice-stock.cfg").write_text("stock\n")
            import hashlib
            digest=hashlib.sha256((stock/".leon-voice-stock.cfg").read_bytes()).hexdigest()
            (stock/".leon-voice-stock.sha256").write_text(digest+"\n")
            (stock/"quasar.cfg").write_text("altered\n" if bad_config else "stock\n")
            if stock_initial:(fixture/"stock_on").touch()
            q=fixture/"q"
            q.write_text("#!/bin/sh\ncase \"$1\" in\nstart)\n  echo start >> \"$R4DIAG_FIXTURE_DIR/qcalls\"\n  touch \"$R4DIAG_FIXTURE_DIR/stock_on\"\n  ;;\n*) exit 12;;\nesac\n")
            q.chmod(0o700)
            bindir=fixture/"bin";bindir.mkdir()
            pidof=bindir/"pidof"
            pidof.write_text("#!/bin/sh\n[ -f \"$R4DIAG_FIXTURE_DIR/stock_on\" ] || exit 1\ncase \"$1\" in maind|quasar_launcher2) echo 23456; exit 0;; *) exit 1;; esac\n")
            pidof.chmod(0o700)
            env=os.environ.copy()
            env.update(PATH=str(bindir)+":"+env["PATH"],R4DIAG_FIXTURE="fixture",R4DIAG_FIXTURE_DIR=str(fixture))
            ctl=subprocess.Popen(["sleep","30"])
            guardian=None
            try:
                ticks=read_owner_ticks(ctl.pid)
                guardian=subprocess.Popen(["sh",str(SRC),"watch",str(stage),str(ctl.pid),ticks,"1" if timeout else "15"],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                for _ in range(80):
                    if (stage/"guardian-armed").exists():break
                    if guardian.poll() is not None:break
                    time.sleep(.05)
                assert (stage/"guardian-armed").exists(),f"{name}: guardian not armed, rc={guardian.poll()}"
                (stage/"stock-stop-attempted").touch()
                if finished: (stage/"guardian-finished").touch()
                if owner_lost:
                    ctl.kill()
                    ctl.wait(timeout=5)
                out,err=guardian.communicate(timeout=10)
                result=(stage/"guardian-result").read_text() if (stage/"guardian-result").exists() else ""
                calls=(fixture/"qcalls").read_text() if (fixture/"qcalls").exists() else ""
                if name=="owner_lost_restores_stock":
                    assert guardian.returncode==0,(out,err,result)
                    assert "GUARDIAN_STOCK_RESTORED=confirmed" in result,result
                    assert calls=="start\n",calls
                elif name=="stock_already_up":
                    assert guardian.returncode==0,(out,err)
                    assert "NO_RESTORE_REQUIRED" in result
                    assert not calls,calls
                elif name=="bad_config_refuses":
                    assert guardian.returncode!=0,(out,err)
                    assert "RECOVERY_FAILED=stock_preflight" in result
                    assert not calls,calls
                elif name=="healthy_finished_no_restart":
                    assert guardian.returncode==0,(out,err)
                    assert not calls,calls
                elif name=="owner_alive_deadline_does_not_race":
                    assert guardian.returncode==0,(out,err)
                    assert "RECOVERY_DEFERRED_TO_LIVE_CONTROLLER" in result
                    assert not calls,calls
                else:raise AssertionError(name)
                print("R4DIAG_GUARD_"+name.upper()+"_PASS")
            finally:
                if ctl.poll() is None: ctl.terminate();ctl.wait(timeout=5)
                if guardian is not None and guardian.poll() is None:guardian.kill();guardian.wait(timeout=5)
    finally:
        shutil.rmtree(stage.parent,ignore_errors=True)

def main():
    run_case("owner_lost_restores_stock",owner_lost=True)
    run_case("stock_already_up",owner_lost=True,stock_initial=True)
    run_case("bad_config_refuses",owner_lost=True,bad_config=True)
    run_case("healthy_finished_no_restart",finished=True)
    run_case("owner_alive_deadline_does_not_race",timeout=True)
    print("R4DIAG_GUARD_FIXTURES_5_OF_5_PASS")

if __name__=="__main__":main()
