#!/usr/bin/env python3
"""Real orchestration host fixture: offline curl, fake SSH and synthetic stock.

Tests wrapper with pinned real source files and confirms one owner command
stages only the intended controller and archives only the latest failed trial.
Never connects to any device or accesses any real credentials.
"""
from pathlib import Path
import os, shutil, subprocess, tempfile, uuid
from test_stage_fixed_detached import STAGED, OLD

HERE=Path(__file__).parent
WRAPPER=HERE/'repair-rearm-from-termux.sh'

def create():
    base=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
    base.mkdir(mode=0o700)
    ctl=base/'v2-dialogue-trial-r4diag.sh'
    ctl.write_text(STAGED)
    ctl.chmod(0o700)
    old=base/'v2-dialogue-trial-r4.sh'
    old.write_text(OLD)
    old.chmod(0o700)
    prior=base/'v2-dialogue-trial-r4diag.sh.before-config-probe.sh'
    prior.write_text('#!/bin/sh\n# original before config instrumentation\n')
    prior.chmod(0o700)
    guard=base/'v2-guardian-r4diag.sh'
    guard.write_text('#!/bin/sh\n# GUARDIAN_STOCK_RESTORED=confirmed\n')
    guard.chmod(0o700)
    prev=base/'v2-dialogue-trial-r4diag.failed-config-20261210'
    prev.mkdir(mode=0o700)
    (prev/'controller.log').write_text('FIRST_TRIAL_PRESERVED')
    trial=base/'v2-dialogue-trial-r4diag'
    trial.mkdir(mode=0o700)
    (trial/'controller.log').write_text('JACOB_CONVERSATION_ERROR=config_permissions\n')
    (trial/'client.json').write_text('SECOND_PRIVATE_FAKE_TOKEN')
    (trial/'client.json').chmod(0o600)
    return base,ctl,guard,trial,prev

def main():
    subprocess.run(['bash','-n',str(WRAPPER)],check=True)
    subprocess.run(['sh','-n',str(HERE/'archive-legacy-child-trial.sh')],check=True)
    with tempfile.TemporaryDirectory(prefix='r4diag-repair-wrapper-fixture-') as name:
      tmp=Path(name)
      home=tmp/'home';home.mkdir()
      (home/'alice-mini2-phone').write_text('FAKE_KEY_NOT_USED')
      dest=home/'jacob-r4diag';dest.mkdir()
      (home/'.jacob-frontend-stage').write_text('TEMP_STAGE_TO_BE_SET')
      phone=dest/'r4diag-phone.sh'
      phone.write_text('#!/bin/bash\n[ "$1" = --verify ] || exit 2\n'
                       'echo R4DIAG_MOCK_PREPARED_BINARY_VERIFIED\n')
      bins=tmp/'bin';bins.mkdir()
      pidof=bins/'pidof'
      pidof.write_text('#!/bin/sh\n[ "$R4DIAG_MOCK_STOCK" = yes ] || exit 1\n'
                       'case "$1" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n')
      pidof.chmod(0o700)
      ssh=bins/'ssh'
      ssh.write_text('''#!/bin/bash
set -eu
while [[ $# -gt 0 ]]; do
 case "$1" in root@*) shift;break;; *) shift;; esac
done
[[ $# -ge 1 ]] || exit 2
exec bash -c "$1"
''')
      ssh.chmod(0o700)
      curl=bins/'curl'
      curl.write_text('''#!/bin/bash
set -eu
dst= url=
while [[ $# -gt 0 ]]; do
 case "$1" in
 -o) dst="$2";shift 2;;
 --max-time|--retry) shift 2;;
 http*) url="$1";shift;;
 *) shift;;
 esac
done
[ -n "$dst" ] && [ -n "$url" ] || exit 2
file="\${url##*/}"
case "$file" in
 fix_detached_target.py|stage_fixed_detached_target.sh|archive-legacy-child-trial.sh) ;;
 *) exit 6;;
esac
cp "$R4DIAG_FIXTURE_SRC/$file" "$dst"
if [ "$R4DIAG_MOCK_TAMPER" = yes ]; then echo TAMPER >> "$dst"; fi
''')
      curl.chmod(0o700)
      env=os.environ.copy()
      env.update(HOME=str(home),PATH=str(bins)+':'+env['PATH'],R4DIAG_MOCK_STOCK='yes',
                 R4DIAG_FIXTURE_SRC=str(HERE),R4DIAG_MOCK_TAMPER='no')
      base,ctl,guard,trial,prev=create()
      try:
        (home/'.jacob-frontend-stage').write_text(str(base)+'\n')
        p=subprocess.run(['bash',str(WRAPPER),'--repair-only'],env=env,
                         capture_output=True,text=True,timeout=20)
        assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
        assert 'R4DIAG_REPAIR_PINNED_SCRIPTS_VERIFIED' in p.stdout
        print('R4DIAG_WRAPPER_GIT_BLOB_PINNED_SOURCES_PASS')
        assert 'R4DIAG_CORRECT_DETACHED_TARGET_STAGED_STOCK_UNTOUCHED' in p.stdout,p.stdout
        assert 'v2-dialogue-trial-r4diag.sh" detached "$stage"' in ctl.read_text()
        assert 'v2-dialogue-trial-r4.sh" detached "$stage"' not in ctl.read_text()
        print('R4DIAG_WRAPPER_REPAIRED_REAL_CHILD_PATH_PASS')
        archived=base/'v2-dialogue-trial-r4diag.failed-legacy-child-20261210'
        assert archived.is_dir() and not trial.exists()
        assert (archived/'client.json').read_text()=='SECOND_PRIVATE_FAKE_TOKEN'
        assert (archived/'controller.log').read_text()=='JACOB_CONVERSATION_ERROR=config_permissions\n'
        assert (prev/'controller.log').read_text()=='FIRST_TRIAL_PRESERVED'
        print('R4DIAG_WRAPPER_ARCHIVED_SECOND_AND_KEPT_FIRST_PASS')
        assert 'R4DIAG_REPAIR_AND_ARCHIVE_COMPLETE' in p.stdout
        assert 'R4DIAG_NO_VOICE_TEST_PERFORMED' in p.stdout
        assert 'SECOND_PRIVATE_FAKE_TOKEN' not in p.stdout+p.stderr
        assert not (base/'stock-stop-attempted').exists()
        print('R4DIAG_WRAPPER_NO_STOCK_STOP_OR_SECRET_OUTPUT_PASS')
        p2=subprocess.run(['bash',str(WRAPPER),'--repair-only'],env=env,
                          capture_output=True,text=True,timeout=20)
        assert p2.returncode!=0
        assert 'R4DIAG_CHILD_FIX_ERROR=' in p2.stdout
        assert archived.is_dir()
        print('R4DIAG_WRAPPER_REPEAT_FAIL_CLOSED_PASS')
      finally:shutil.rmtree(base,ignore_errors=True)
      # A tampered script fails BEFORE connecting to SSH or staging.
      base,ctl,guard,trial,prev=create()
      try:
        (home/'.jacob-frontend-stage').write_text(str(base)+'\n')
        tampered=env.copy();tampered['R4DIAG_MOCK_TAMPER']='yes'
        bad=subprocess.run(['bash',str(WRAPPER),'--repair-only'],env=tampered,
                           capture_output=True,text=True,timeout=20)
        assert bad.returncode!=0,(bad.stdout,bad.stderr)
        assert 'R4DIAG_REPAIR_ERROR=hash_' in bad.stdout,bad.stdout
        assert ctl.read_text()==STAGED
        assert trial.is_dir()
        print('R4DIAG_WRAPPER_HASH_MISMATCH_REFUSED_PASS')
      finally:shutil.rmtree(base,ignore_errors=True)
    print('R4DIAG_REPAIR_REARM_HOST_FIXTURES_6_OF_6_PASS')

if __name__=='__main__':main()
