#!/usr/bin/env python3
"""Test atomic R4diag failure-site staging against mocked SSH, no hardware."""
import os
import subprocess
import tempfile
import shutil
import hashlib
import uuid
from pathlib import Path

HERE=Path(__file__).parent

CONTROLLER='''#!/bin/sh
stage=$2
d="$stage/v2-dialogue-trial-r4diag"
bin_dir="$stage/v2-binaries-r4diag"
private_config() {
 [ -f "$d/client.json" ] && [ ! -L "$d/client.json" ] || return 1
 LC_ALL=C ls -ld "$d/client.json" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'
}
muted() { :; }
case "$1" in
 launch) private_config || { rm -f "$d/client.json"; die config_permissions; };;
 detached)
  private_config || die config_permissions
  ;;
esac
'''

def main():
  stage=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
  stage.mkdir(mode=0o700)
  try:
    with tempfile.TemporaryDirectory(prefix='r4diag-host-stage-') as name:
      home=Path(name)/'home'; home.mkdir()
      (home/'.jacob-frontend-stage').write_text(str(stage)+'\n')
      (home/'alice-mini2-phone').write_text('FAKE\n')
      bdir=home/'jacob-r4diag';bdir.mkdir()
      shutil.copy2(HERE/'instrument_config_failure.py',bdir/'instrument_config_failure.py')
      phone=bdir/'r4diag-phone.sh'
      phone.write_text('#!/bin/bash\n[ "$1" = --verify ] || exit 2\necho MOCK_R4DIAG_VERIFIED\n')
      controller=stage/'v2-dialogue-trial-r4diag.sh';controller.write_text(CONTROLLER)
      oldsha=hashlib.sha256(controller.read_bytes()).hexdigest()
      guard=stage/'v2-guardian-r4diag.sh'
      guard.write_text('#!/bin/sh\n# GUARDIAN_STOCK_RESTORED=confirmed\n')
      trial=stage/'v2-dialogue-trial-r4diag';trial.mkdir(mode=0o700)
      (trial/'controller.log').write_text('JACOB_CONVERSATION_ERROR=config_permissions\n')
      client=trial/'client.json';client.write_text('SECRET_THAT_MUST_NOT_BE_PRINTED');client.chmod(0o600)
      bindir=Path(name)/'bin';bindir.mkdir()
      ssh=bindir/'ssh';ssh.write_text('''#!/bin/bash
set -eu
while [[ $# -gt 0 ]]; do
 case "$1" in root@*) shift; break ;; *) shift ;; esac
done
[[ $# -ge 1 ]] || exit 2
exec bash -c "$1"
''');ssh.chmod(0o700)
      pidof=bindir/'pidof'
      pidof.write_text('#!/bin/sh\ncase "$1" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n')
      pidof.chmod(0o700)
      env=os.environ.copy();env['HOME']=str(home);env['PATH']=str(bindir)+':'+env['PATH']
      p=subprocess.run(['bash',str(HERE/'stage_config_instrumentation.sh'),'--stage-only'],
                       env=env,capture_output=True,text=True,timeout=12)
      assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
      assert 'R4DIAG_CONFIG_FAILURE_INSTRUMENTATION_STAGED_STOCK_UNTOUCHED' in p.stdout,p.stdout
      assert 'R4DIAG_PREVIOUS_FAILED_TRIAL_PRESERVED' in p.stdout,p.stdout
      assert controller.read_text().count('R4DIAG_CONFIG_FAIL_CONTEXT')==1
      assert 'SECRET_THAT_MUST_NOT_BE_PRINTED' not in p.stdout+p.stderr
      assert (stage/'v2-dialogue-trial-r4diag.sh.before-config-probe.sh').read_bytes()==CONTROLLER.encode()
      assert hashlib.sha256((stage/'v2-dialogue-trial-r4diag.sh.before-config-probe.sh').read_bytes()).hexdigest()==oldsha
      assert (trial/'controller.log').read_text()=='JACOB_CONVERSATION_ERROR=config_permissions\n'
      assert client.read_text()=='SECRET_THAT_MUST_NOT_BE_PRINTED'
      assert not (trial/'stock-stop-attempted').exists()
      print('R4DIAG_STAGE_ISOLATED_CONTROLLER_PASS')
      print('R4DIAG_STAGE_PREVIOUS_LOG_AND_CLIENT_UNMODIFIED_PASS')
      print('R4DIAG_STAGE_ORIGINAL_SHA_BACKUP_PASS')
      print('R4DIAG_STAGE_STOCK_NOT_STOPPED_PASS')
      p2=subprocess.run(['bash',str(HERE/'stage_config_instrumentation.sh'),'--stage-only'],
                        env=env,capture_output=True,text=True,timeout=12)
      assert p2.returncode!=0,(p2.stdout,p2.stderr)
      assert controller.read_text().count('R4DIAG_CONFIG_FAIL_CONTEXT')==1
      print('R4DIAG_STAGE_SECOND_ATTEMPT_FAIL_CLOSED_PASS')
  finally:
    shutil.rmtree(stage,ignore_errors=True)
  print('R4DIAG_STAGE_HOST_FIXTURES_5_OF_5_PASS')

if __name__=='__main__':main()
