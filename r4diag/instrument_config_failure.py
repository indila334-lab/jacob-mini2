#!/usr/bin/env python3
"""Instrument exactly the staged R4diag controller's two config_permissions sites.

Does not alter runtime checks or remove their failure behavior; no credentials
or config content is logged. Fail closed if source layout is unexpected.
"""
from pathlib import Path
import sys

INSTRUMENT_MARKER = "R4DIAG_CONFIG_FAIL_CONTEXT"

HELPER = '''r4diag_config_failure() {
  # Called only if private_config has ALREADY failed; no contents are read.
  context=$1
  config_path="$d/client.json"
  printf 'R4DIAG_CONFIG_FAIL_CONTEXT=%s\n' "$context"
  printf 'R4DIAG_CONFIG_TEST_PATH=%s\n' "$config_path"
  if [ -e "$config_path" ]; then v=yes; else v=no; fi
  printf 'R4DIAG_CONFIG_TEST_EXISTS=%s\n' "$v"
  if [ -f "$config_path" ]; then v=yes; else v=no; fi
  printf 'R4DIAG_CONFIG_TEST_REGULAR=%s\n' "$v"
  if [ -L "$config_path" ]; then v=yes; else v=no; fi
  printf 'R4DIAG_CONFIG_TEST_SYMLINK=%s\n' "$v"
  if [ -r "$config_path" ]; then v=yes; else v=no; fi
  printf 'R4DIAG_CONFIG_TEST_READABLE=%s\n' "$v"
  if [ -e "$config_path" ]; then
    mode=$(LC_ALL=C ls -ld "$config_path" 2>/dev/null | awk 'NR==1 {print $1}')
    printf 'R4DIAG_CONFIG_TEST_MODE=%s\n' "$mode"
  else
    printf 'R4DIAG_CONFIG_TEST_MODE=absent\n'
  fi
  if LC_ALL=C ls -ld "$config_path" 2>/dev/null | awk 'NR==1 {ok=($1=="-rw-------")} END {exit !ok}'; then
    printf 'R4DIAG_CONFIG_TEST_EXACT_600=PASS\n'
  else
    printf 'R4DIAG_CONFIG_TEST_EXACT_600=FAIL\n'
  fi
}
'''

# Same exact branches as in the owner-staged controller, not an alternate launcher.
ANCHORS = (
    ('private_config || { rm -f "$d/client.json"; die config_permissions; }',
     'private_config || { r4diag_config_failure launch; rm -f "$d/client.json"; die config_permissions; }'),
    ('  private_config || die config_permissions',
     '  private_config || { r4diag_config_failure detached; die config_permissions; }'),
)


def instrument(s: str) -> str:
    if INSTRUMENT_MARKER in s:
        raise ValueError("already instrumented, refusing second patch")
    for needed in ('d="$stage/v2-dialogue-trial-r4diag"',
                   'bin_dir="$stage/v2-binaries-r4diag"',
                   'muted() {'):
        if s.count(needed) != 1:
            raise ValueError(f"missing or ambiguous R4diag anchor: {needed}")
    for a, b in ANCHORS:
        if s.count(a) != 1:
            raise ValueError(f"expected single config_permissions branch: {a}")
        s = s.replace(a, b)
    s = s.replace('muted() {', HELPER + 'muted() {', 1)
    assert s.count(INSTRUMENT_MARKER) == 1
    assert s.count('die config_permissions') == 2
    return s


def main():
    if len(sys.argv) != 3:
        raise SystemExit('usage: instrument_config_failure.py OLD_CONTROLLER NEW_CONTROLLER')
    source = Path(sys.argv[1])
    dest = Path(sys.argv[2])
    if source.is_symlink() or not source.is_file() or dest.exists() or dest.is_symlink():
        raise SystemExit('bad input/output file state')
    data = source.read_text(encoding='utf-8')
    patched = instrument(data)
    with dest.open('x', encoding='utf-8') as f:
        f.write(patched)
    dest.chmod(0o700)
    print('R4DIAG_CONFIG_INSTRUMENTED_NO_SECRET_LOGGING')


if __name__ == '__main__':
    main()
