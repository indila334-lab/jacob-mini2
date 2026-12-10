#!/usr/bin/env python3
"""Exercise R4diag follow-up fix against fake SSH + real released ELF assets.

All device files under a synthetic /dev/shm stage; mocked pidof, no real SSH,
no system services and no microphone. Downloads only PUBLIC release assets.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

HERE=Path(__file__).parent
STAGE_SCRIPT=HERE/'install_followup_fix_from_termux.sh'
OLD_SHA='4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e'
NEW_SHA='ebefd18cccce118cd54c2477afacaad156d3c11e7567b07e9cb1cab2ff2d534d'
ANCHOR='verify_binary jacob_followup_capture '

def hashfile(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def fetch(url,output):
    subprocess.run(['curl','-fLsS','--retry','2','--max-time','60',url,'-o',str(output)],check=True,timeout=80)

def main():
    subprocess.run(['bash','-n',str(STAGE_SCRIPT)],check=True)
    import sys
    sys.path.insert(0,str(HERE))
    from patch_followup_digest import patch,OLD
    script='''#!/bin/sh
set -eu
d="$stage/v2-dialogue-trial-r4diag"
bin_dir="$stage/v2-binaries-r4diag"
# R4DIAG_CONFIG_FAIL_CONTEXT
# JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4diag.sh" detached "$stage"
verify_binary jacob_followup_capture '''+OLD+'\n'
    fresh=patch(script,NEW_SHA)
    assert ANCHOR+OLD not in fresh
    assert ANCHOR+NEW_SHA in fresh
    assert len(fresh)==len(script)
    assert 'd="$stage/v2-dialogue-trial-r4diag"' in fresh
    assert 'bin_dir="$stage/v2-binaries-r4diag"' in fresh
    try:patch(fresh,NEW_SHA)
    except ValueError:pass
    else:raise AssertionError('double patch not rejected')
    print('R4DIAG_FOLLOWFIX_ONLY_FOLLOWUP_DIGEST_CHANGED_PASS')
    with tempfile.TemporaryDirectory(prefix='r4diag-f2-host-') as name:
        tmp=Path(name)
        oldelf=tmp/'old.elf'
        fetch('https://github.com/indila334-lab/jacob-mini2/releases/download/v2-followup-capture-20261210/jacob_followup_capture',oldelf)
        assert hashfile(oldelf)==OLD_SHA
        print('R4DIAG_FOLLOWFIX_ORIGINAL_ELF_VERIFIED_PASS')
        base=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
        base.mkdir(mode=0o700)
        try:
            old_dir=base/'v2-binaries-r4';old_dir.mkdir(mode=0o700)
            new_dir=base/'v2-binaries-r4diag';new_dir.mkdir(mode=0o700)
            # Same inode as original R4 follow-up, like the real prepared pack.
            shutil.copy2(oldelf,old_dir/'jacob_followup_capture')
            os.link(old_dir/'jacob_followup_capture',new_dir/'jacob_followup_capture')
            (old_dir/'jacob_followup_capture').chmod(0o700)
            ctl=base/'v2-dialogue-trial-r4diag.sh';ctl.write_text(script);ctl.chmod(0o700)
            guard=base/'v2-guardian-r4diag.sh'
            guard.write_text('#!/bin/sh\n# GUARDIAN_STOCK_RESTORED=confirmed\n');guard.chmod(0o700)
            trial=base/'v2-dialogue-trial-r4diag';trial.mkdir(mode=0o700)
            for x in ('exit','restored','guardian-finished'):
                (trial/x).write_text('1\n')
            (trial/'controller.log').write_text('JACOB_DIALOGUE_TURNS_COMPLETED=1\nJACOB_V2_RESTORE=confirmed\n')
            home=tmp/'home';home.mkdir()
            (home/'.jacob-frontend-stage').write_text(str(base)+'\n')
            (home/'alice-mini2-phone').write_text('SYNTHETIC_FAKE')
            pack=home/'jacob-r4diag';pack.mkdir()
            phone=pack/'r4diag-phone.sh'
            phone.write_text('#!/bin/bash\n[ "$1" = --verify ] || exit 2\necho R4DIAG_STOCK_RUNNING\n')
            phone.chmod(0o700)
            binpath=tmp/'bin';binpath.mkdir()
            pidof=binpath/'pidof'
            pidof.write_text('#!/bin/sh\n'
                             '[ "$FAKE_STOCK" = yes ] || exit 1\n'
                             'case "$1" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n')
            pidof.chmod(0o700)
            ssh=binpath/'ssh'
            ssh.write_text('''#!/bin/bash
set -eu
while [[ $# -gt 0 ]]; do
 case "$1" in root@*) shift;break;; *) shift;; esac
done
[[ $# -ge 1 ]] || exit 2
exec sh -c "$1"
''')
            ssh.chmod(0o700)
            env=os.environ.copy()
            env.update(HOME=str(home),PATH=str(binpath)+':'+env['PATH'],FAKE_STOCK='yes')
            r=subprocess.run(['bash',str(STAGE_SCRIPT),'--stage-only'],
                             capture_output=True,text=True,env=env,timeout=100)
            assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
            assert 'R4DIAG_FOLLOWFIX_STAGED_READY_SEPARATE_LIVE' in r.stdout,r.stdout
            assert 'R4DIAG_FOLLOWFIX_ALICE_STOCK_UNTOUCHED' in r.stdout,r.stdout
            assert 'R4DIAG_FOLLOWFIX_NO_VOICE_RUN' in r.stdout,r.stdout
            assert hashfile(old_dir/'jacob_followup_capture')==OLD_SHA
            assert hashfile(new_dir/'jacob_followup_capture')==NEW_SHA
            assert (new_dir/'jacob_followup_capture').stat().st_ino!=(old_dir/'jacob_followup_capture').stat().st_ino
            assert ctl.read_text()==fresh
            print('R4DIAG_FOLLOWFIX_REAL_RELEASE_INSTALLED_ISOLATED_PASS')
            assert (base/'v2-dialogue-trial-r4diag.first-voice-20261210/controller.log').read_text()=='JACOB_DIALOGUE_TURNS_COMPLETED=1\nJACOB_V2_RESTORE=confirmed\n'
            assert not trial.exists()
            assert (base/'v2-dialogue-trial-r4diag.sh.before-followup-gate-fix.sh').read_text()==script
            assert hashfile(new_dir/'jacob_followup_capture.before-followup-gate-fix')==OLD_SHA
            print('R4DIAG_FOLLOWFIX_FIRST_TURN_LOG_AND_BACKUPS_PRESERVED_PASS')
            r2=subprocess.run(['bash',str(STAGE_SCRIPT),'--stage-only'],
                              capture_output=True,text=True,env=env,timeout=100)
            assert r2.returncode!=0,(r2.returncode,r2.stdout,r2.stderr)
            assert hashfile(old_dir/'jacob_followup_capture')==OLD_SHA
            assert hashfile(new_dir/'jacob_followup_capture')==NEW_SHA
            print('R4DIAG_FOLLOWFIX_REPEAT_FAIL_CLOSED_PASS')
        finally:shutil.rmtree(base,ignore_errors=True)
    print('R4DIAG_FOLLOWFIX_HOST_FIXTURES_5_OF_5_PASS')

if __name__=='__main__':main()
