#!/usr/bin/env python3
"""Host-only fake-SSH deployment fixture for the isolated child target fix."""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import tempfile
import uuid

HERE=Path(__file__).parent
STAGED='''#!/bin/sh
set -eu
stage="$2"
d="$stage/v2-dialogue-trial-r4diag"
bin_dir="$stage/v2-binaries-r4diag"
# R4diag has a separate watcher: /v2-guardian-r4diag.sh
# R4DIAG_CONFIG_FAIL_CONTEXT
# r4diag_config_failure launch
# r4diag_config_failure detached
case "$1" in
 launch)
  JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage" </dev/null >"$d/controller.log" 2>&1 &
  ;;
 detached) echo R4DIAG_DIAGNOSTIC_CHILD ;;
esac
'''
OLD='#!/bin/sh\n# original R4 stays unchanged\nexit 0\n'

def main():
 base=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
 base.mkdir(mode=0o700)
 try:
  with tempfile.TemporaryDirectory(prefix='r4diag-child-stage-fixture-') as name:
   home=Path(name)/'home';home.mkdir()
   (home/'.jacob-frontend-stage').write_text(str(base)+'\n')
   (home/'alice-mini2-phone').write_text('FAKE_KEY_NOT_USED')
   patcherdir=home/'jacob-r4diag';patcherdir.mkdir()
   shutil.copy2(HERE/'fix_detached_target.py',patcherdir/'fix_detached_target.py')
   ctl=base/'v2-dialogue-trial-r4diag.sh';ctl.write_text(STAGED);ctl.chmod(0o700)
   prior=base/'v2-dialogue-trial-r4.sh';prior.write_text(OLD);prior.chmod(0o700)
   guard=base/'v2-guardian-r4diag.sh'
   guard.write_text('#!/bin/sh\n# GUARDIAN_STOCK_RESTORED=confirmed\n');guard.chmod(0o700)
   trial=base/'v2-dialogue-trial-r4diag';trial.mkdir(mode=0o700)
   (trial/'controller.log').write_text('JACOB_CONVERSATION_ERROR=config_permissions\n')
   (trial/'client.json').write_text('PRIVATE_SYNTHETIC_CLIENT')
   (trial/'client.json').chmod(0o600)
   mockbin=Path(name)/'bin';mockbin.mkdir()
   pidof=mockbin/'pidof'
   pidof.write_text('#!/bin/sh\n[ "$R4DIAG_MOCK_STOCK" = yes ] || exit 1\ncase "$1" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n')
   pidof.chmod(0o700)
   ssh=mockbin/'ssh'
   ssh.write_text('''#!/bin/bash
set -eu
while [[ $# -gt 0 ]]; do
 case "$1" in root@*) shift;break;; *) shift;; esac
done
[[ $# -ge 1 ]] || exit 2
exec bash -c "$1"
''')
   ssh.chmod(0o700)
   env=os.environ.copy()
   env.update(HOME=str(home),PATH=str(mockbin)+':'+env['PATH'],
              R4DIAG_MOCK_STOCK='yes')
   before=hashlib.sha256(ctl.read_bytes()).hexdigest()
   run=subprocess.run(['bash',str(HERE/'stage_fixed_detached_target.sh'),'--stage-only'],
                      env=env,capture_output=True,text=True,timeout=12)
   assert run.returncode==0,(run.returncode,run.stdout,run.stderr)
   assert 'R4DIAG_CORRECT_DETACHED_TARGET_STAGED_STOCK_UNTOUCHED' in run.stdout
   assert 'R4DIAG_NO_LIVE_RUN' in run.stdout
   assert 'PRIVATE_SYNTHETIC_CLIENT' not in run.stdout+run.stderr
   assert 'v2-dialogue-trial-r4diag.sh" detached "$stage"' in ctl.read_text()
   assert 'v2-dialogue-trial-r4.sh" detached "$stage"' not in ctl.read_text()
   print('R4DIAG_STAGE_DETACHED_TARGET_ONLY_PASS')
   backup=base/'v2-dialogue-trial-r4diag.sh.before-detached-target-fix.sh'
   assert hashlib.sha256(backup.read_bytes()).hexdigest()==before
   assert backup.read_text()==STAGED
   assert prior.read_text()==OLD
   print('R4DIAG_STAGE_ORIGINAL_AND_R4_BACKUP_PASS')
   assert (trial/'controller.log').read_text()=='JACOB_CONVERSATION_ERROR=config_permissions\n'
   assert (trial/'client.json').read_text()=='PRIVATE_SYNTHETIC_CLIENT'
   assert not (trial/'stock-stop-attempted').exists()
   print('R4DIAG_STAGE_TRIAL_SECRETS_AND_STOCK_UNTOUCHED_PASS')
   again=subprocess.run(['bash',str(HERE/'stage_fixed_detached_target.sh'),'--stage-only'],
                        env=env,capture_output=True,text=True,timeout=12)
   assert again.returncode!=0,(again.returncode,again.stdout,again.stderr)
   assert 'R4DIAG_CHILD_FIX_ERROR=' in again.stdout
   print('R4DIAG_STAGE_REPEATED_PATCH_FAIL_CLOSED_PASS')
   assert not (base/'v2-dialogue-trial-r4diag.sh.detached-target.new').exists()
   print('R4DIAG_STAGE_NO_LEFTOVER_TEMP_PASS')
 finally:shutil.rmtree(base,ignore_errors=True)
 print('R4DIAG_STAGE_CHILD_FIX_FIXTURES_5_OF_5_PASS')

if __name__=='__main__':main()
