#!/usr/bin/env python3
"""Regression for actual detached process target; synthetic /dev/shm only.

Before patch, launcher forks legacy v2-dialogue-trial-r4.sh and leaves the
R4diag child uninvolved; after patch, it must fork R4diag and redirect the
child output to the R4diag controller.log. No hardware/network/credentials.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import time
import uuid
from fix_detached_target import repair, OLD, NEW

LEGACY = '''#!/bin/sh
case "$1" in
 detached) echo R4DIAG_CHILD_SCRIPT=OLD_R4 ;;
esac
'''
# This fixture preserves the critical source anchors from the real controller.
STAGED = '''#!/bin/sh
set -eu
stage=$2
d="$stage/v2-dialogue-trial-r4diag"
bin_dir="$stage/v2-binaries-r4diag"
# /v2-guardian-r4diag.sh
# R4DIAG_CONFIG_FAIL_CONTEXT
# r4diag_config_failure launch
# r4diag_config_failure detached
case "$1" in
 launch)
  JACOB_V2_INTERNAL=yes nohup setsid sh "$stage/v2-dialogue-trial-r4.sh" detached "$stage" </dev/null >"$d/controller.log" 2>&1 &
  ;;
 detached)
  echo R4DIAG_CHILD_SCRIPT=NEW_R4DIAG
  echo R4DIAG_CHILD_LOG=controller.log
  echo R4DIAG_CONFIG_FAIL_CONTEXT=detached
  echo R4DIAG_CONFIG_TEST_EXISTS=no
  echo JACOB_CONVERSATION_ERROR=config_permissions
  ;;
esac
'''

def await_child_log(path: Path):
    for _ in range(60):
        if path.is_file() and path.read_text().strip():
            return path.read_text()
        time.sleep(0.05)
    raise AssertionError("detached child produced no output")

def main():
    source = STAGED
    assert source.count(OLD) == 1
    try:
        repair(source.replace('bin_dir="$stage/v2-binaries-r4diag"',
                              'bin_dir="broken"'))
        raise AssertionError("accepted wrong controller")
    except ValueError:
        pass
    print("R4DIAG_WRONG_SOURCE_FAIL_CLOSED_PASS")
    patched = repair(source)
    assert patched.count(NEW) == 1 and OLD not in patched
    assert patched.count('R4DIAG_CONFIG_FAIL_CONTEXT') == 2  # fixture comment + emitted marker
    print("R4DIAG_ONE_LINE_TARGET_PATCH_PASS")
    try:
        repair(patched)
        raise AssertionError("patched twice")
    except ValueError:
        pass
    print("R4DIAG_DOUBLE_PATCH_REFUSED_PASS")

    base=Path('/dev/shm')/('jacob-frontend.'+uuid.uuid4().hex[:12])
    base.mkdir(mode=0o700)
    try:
        trial=base/'v2-dialogue-trial-r4diag'
        trial.mkdir(mode=0o700)
        legacy=base/'v2-dialogue-trial-r4.sh'
        legacy.write_text(LEGACY)
        legacy.chmod(0o700)
        diag=base/'v2-dialogue-trial-r4diag.sh'
        diag.write_text(source)
        diag.chmod(0o700)
        subprocess.run(['sh','-n',str(diag)],check=True)
        subprocess.run(['sh',str(diag),'launch',str(base)],
                       check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
        first=await_child_log(trial/'controller.log')
        assert 'R4DIAG_CHILD_SCRIPT=OLD_R4' in first,first
        assert 'R4DIAG_CHILD_SCRIPT=NEW_R4DIAG' not in first,first
        print("R4DIAG_LEGACY_CHILD_BUG_REPRODUCED_PASS")

        (trial/'controller.log').unlink()
        diag.write_text(patched)
        diag.chmod(0o700)
        subprocess.run(['sh','-n',str(diag)],check=True)
        subprocess.run(['sh',str(diag),'launch',str(base)],
                       check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=5)
        second=await_child_log(trial/'controller.log')
        assert 'R4DIAG_CHILD_SCRIPT=NEW_R4DIAG' in second,second
        assert 'R4DIAG_CHILD_SCRIPT=OLD_R4' not in second,second
        assert 'R4DIAG_CHILD_LOG=controller.log' in second,second
        assert 'R4DIAG_CONFIG_FAIL_CONTEXT=detached' in second,second
        assert 'R4DIAG_CONFIG_TEST_EXISTS=no' in second,second
        assert 'JACOB_CONVERSATION_ERROR=config_permissions' in second,second
        assert 'R4DIAG_CONFIG_FAIL_CONTEXT' not in first,first
        print("R4DIAG_INSTRUMENTED_FAILURE_VISIBLE_IN_CHILD_LOG_PASS")
        assert 'R4DIAG_CHILD_SCRIPT=OLD_R4' not in patched
        print("R4DIAG_CORRECT_CHILD_AND_LOG_REPRODUCED_PASS")
        assert legacy.read_text()==LEGACY
        print("R4DIAG_OLD_CONTROLLER_BYTE_IDENTICAL_PASS")
    finally:
        shutil.rmtree(base,ignore_errors=True)
    print("R4DIAG_DETACHED_TARGET_FIXTURES_7_OF_7_PASS")

if __name__=="__main__":
    main()
