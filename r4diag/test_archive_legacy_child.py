#!/usr/bin/env python3
"""Host-only stock-safe R4diag failed-trial archive tests.
All files are synthetic under /dev/shm. Never reaches the actual Mini 2.
"""
from pathlib import Path
import os, shutil, subprocess, tempfile, uuid, time

SCRIPT=Path(__file__).with_name('archive-legacy-child-trial.sh')

def fake_stage():
    base=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
    base.mkdir(mode=0o700)
    trial=base/'v2-dialogue-trial-r4diag'
    trial.mkdir(mode=0o700)
    ctl=base/'v2-dialogue-trial-r4diag.sh'
    # Valid fake shell, marker string only; actual device controller not touched.
    ctl.write_text('#!/bin/sh\n# R4DIAG_CONFIG_FAIL_CONTEXT\n# JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4diag.sh" detached "$stage"\nsleep 30\n')
    ctl.chmod(0o700)
    old=base/'v2-dialogue-trial-r4diag.sh.before-config-probe.sh'
    old.write_text('#!/bin/sh\nexit 0\n')
    old.chmod(0o700)
    wrong=base/'v2-dialogue-trial-r4diag.sh.before-detached-target-fix.sh'
    wrong.write_text('#!/bin/sh\\n# JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage"\\n')
    wrong.chmod(0o700)
    guard=base/'v2-guardian-r4diag.sh'
    guard.write_text('#!/bin/sh\n# GUARDIAN_STOCK_RESTORED=confirmed\n')
    guard.chmod(0o700)
    (trial/'controller.log').write_text('JACOB_CONVERSATION_ERROR=config_permissions\n')
    secret=trial/'client.json'
    secret.write_text('PRIVATE_FIXTURE_SECRET_NEVER_LOG')
    secret.chmod(0o600)
    return base,trial,ctl,guard

def execute(stage,env):
    return subprocess.run(['sh',str(SCRIPT),str(stage)],env=env,
                          capture_output=True,text=True,timeout=10)

def main():
    subprocess.run(['sh','-n',str(SCRIPT)],check=True)
    with tempfile.TemporaryDirectory(prefix='r4diag-archive-mock-') as name:
        pidof=Path(name)/'pidof'
        pidof.write_text('#!/bin/sh\n'
                         '[ "$R4DIAG_FAKE_STOCK" = yes ] || exit 1\n'
                         'case "$1" in maind|quasar_launcher2) exit 0;; *) exit 1;; esac\n')
        pidof.chmod(0o700)
        env=os.environ.copy()
        env['PATH']=name+os.pathsep+env['PATH']
        env['R4DIAG_FAKE_STOCK']='yes'

        base,trial,ctl,guard=fake_stage()
        try:
            r=execute(base,env)
            assert r.returncode==0,(r.returncode,r.stdout,r.stderr)
            archived=base/'v2-dialogue-trial-r4diag.failed-legacy-child-20261210'
            assert 'R4DIAG_LEGACY_CHILD_FAILURE_ARCHIVED_PRIVATE' in r.stdout
            assert 'R4DIAG_ALICE_STOCK_UNTOUCHED' in r.stdout
            assert archived.is_dir() and not trial.exists()
            assert (archived/'client.json').read_text()=='PRIVATE_FIXTURE_SECRET_NEVER_LOG'
            assert (archived/'client.json').stat().st_mode & 0o777==0o600
            assert (archived/'controller.log').read_text()=='JACOB_CONVERSATION_ERROR=config_permissions\n'
            assert 'PRIVATE_FIXTURE_SECRET_NEVER_LOG' not in r.stdout+r.stderr
            print('R4DIAG_ARCHIVE_ATOMIC_PRIVATE_PRESERVATION_PASS')
            r=execute(base,env)
            assert r.returncode!=0 and 'R4DIAG_ARCHIVE_REFUSED=' in r.stdout
            assert archived.is_dir()
            print('R4DIAG_ARCHIVE_REPEAT_REFUSED_PASS')
        finally: shutil.rmtree(base,ignore_errors=True)

        def refusal(name,mutate=None,with_process=False,down=False):
            base,trial,ctl,guard=fake_stage()
            child=None
            try:
                if mutate is not None: mutate(base,trial,ctl,guard)
                if with_process:
                    child=subprocess.Popen(['sh',str(ctl),'detached'],
                                           stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)
                    time.sleep(.15)
                    assert child.poll() is None
                runenv=env.copy()
                if down: runenv['R4DIAG_FAKE_STOCK']='no'
                r=execute(base,runenv)
                assert r.returncode!=0,(name,r.returncode,r.stdout,r.stderr)
                assert 'R4DIAG_ARCHIVE_REFUSED=' in r.stdout,(name,r.stdout)
                assert trial.is_dir(),name
                assert not (base/'v2-dialogue-trial-r4diag.failed-legacy-child-20261210').exists(),name
                assert (trial/'client.json').read_text()=='PRIVATE_FIXTURE_SECRET_NEVER_LOG'
                assert 'PRIVATE_FIXTURE_SECRET_NEVER_LOG' not in r.stdout+r.stderr
                print('R4DIAG_ARCHIVE_'+name.upper()+'_REFUSED_PASS')
            finally:
                if child:
                    child.terminate()
                    child.wait(timeout=5)
                shutil.rmtree(base,ignore_errors=True)

        refusal('stock_down',down=True)
        refusal('armed',mutate=lambda b,t,c,g:(t/'armed').touch())
        refusal('stock_stop_marker',mutate=lambda b,t,c,g:(t/'stock-stop-attempted').touch())
        refusal('no_config_probe',mutate=lambda b,t,c,g:c.write_text('#!/bin/sh\nexit 0\n'))
        refusal('old_controller_process_running',with_process=True)
        refusal('wrong_mode',mutate=lambda b,t,c,g:(t/'client.json').chmod(0o644))
        refusal('old_route_not_fixed',mutate=lambda b,t,c,g:c.write_text('#!/bin/sh\n# R4DIAG_CONFIG_FAIL_CONTEXT\n# JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage"\n'))
    print('R4DIAG_LEGACY_ARCHIVE_FIXTURES_9_OF_9_PASS')

if __name__=='__main__':main()
