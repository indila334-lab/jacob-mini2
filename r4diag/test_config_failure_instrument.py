#!/usr/bin/env python3
"""Host fixtures for the real R4diag failure-site patcher, synthetic data only."""
import subprocess
import tempfile
from pathlib import Path
from instrument_config_failure import instrument

SOURCE = '''#!/bin/sh
set -eu
stage="$1"
d="$stage/v2-dialogue-trial-r4diag"
bin_dir="$stage/v2-binaries-r4diag"
private_config() {
 [ -f "$d/client.json" ] && [ ! -L "$d/client.json" ] || return 1
 LC_ALL=C ls -ld "$d/client.json" | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'
}
muted() { :; }
case "$2" in
 launch) private_config || { rm -f "$d/client.json"; die config_permissions; };;
 detached)
  private_config || die config_permissions
  ;;
esac
'''

def main():
    patched = instrument(SOURCE)
    assert patched.count('r4diag_config_failure launch') == 1
    assert patched.count('r4diag_config_failure detached') == 1
    try: instrument(patched)
    except ValueError: pass
    else: raise AssertionError('patch not idempotence-guarded')
    helper = patched[patched.index('r4diag_config_failure() {'):patched.index('muted() {')]
    with tempfile.TemporaryDirectory(prefix='r4diag-config-site-fixture-') as name:
        base=Path(name)
        trial=base/'v2-dialogue-trial-r4diag'
        trial.mkdir()
        client=trial/'client.json'
        client.write_text('SECRET_TOKEN_SHOULD_NOT_APPEAR')
        runner=base/'run.sh'
        runner.write_text('#!/bin/sh\nset -eu\nd="$1/v2-dialogue-trial-r4diag"\n'
                          +helper+'r4diag_config_failure detached\n')
        subprocess.run(['sh','-n',str(runner)],check=True)
        for mode,expected in [(0o600,'PASS'),(0o644,'FAIL')]:
            client.chmod(mode)
            result=subprocess.run(['sh',str(runner),name],capture_output=True,text=True,timeout=5)
            assert result.returncode==0,(result.stdout,result.stderr)
            assert 'R4DIAG_CONFIG_FAIL_CONTEXT=detached' in result.stdout
            assert 'R4DIAG_CONFIG_TEST_EXISTS=yes' in result.stdout
            assert 'R4DIAG_CONFIG_TEST_REGULAR=yes' in result.stdout
            assert 'R4DIAG_CONFIG_TEST_SYMLINK=no' in result.stdout
            assert 'R4DIAG_CONFIG_TEST_EXACT_600='+expected in result.stdout
            assert 'SECRET_TOKEN_SHOULD_NOT_APPEAR' not in result.stdout
            print(f'R4DIAG_INSTRUMENT_MODE_{mode:o}_{expected}_PASS')
        client.unlink()
        result=subprocess.run(['sh',str(runner),name],capture_output=True,text=True,timeout=5)
        assert 'R4DIAG_CONFIG_TEST_EXISTS=no' in result.stdout
        assert 'R4DIAG_CONFIG_TEST_MODE=absent' in result.stdout
        assert 'R4DIAG_CONFIG_TEST_EXACT_600=FAIL' in result.stdout
        print('R4DIAG_INSTRUMENT_MISSING_FILE_PASS')
        try:instrument(SOURCE.replace('bin_dir="$stage/v2-binaries-r4diag"',
                                      'bin_dir="wrong"'))
        except ValueError:pass
        else:raise AssertionError('unknown controller version accepted')
        print('R4DIAG_INSTRUMENT_WRONG_SOURCE_REFUSED_PASS')
    print('R4DIAG_CONFIG_INSTRUMENT_HOST_4_OF_4_PASS')

if __name__ == '__main__': main()
