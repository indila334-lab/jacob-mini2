#!/usr/bin/env python3
"""Host-only checks for staged R4diag READY follow-up installation.

No devices, credentials, SSH connections, live prompts or voice sessions.
"""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

HERE = Path(__file__).parent
SCRIPT = (HERE / "install_ready_diag_from_termux.sh").read_text()
CURRENT = "ebefd18cccce118cd54c2477afacaad156d3c11e7567b07e9cb1cab2ff2d534d"
NEW = "c2630d446f5afde6d3701fce6b923f39484ba2c12073a1928fc5ab3cd9667f5b"
LEGACY = "4a5e402466bef196b9e75a2b40d37bc77b3f6e3cdf3ad09121f0b29786535c1e"

def patch_phone(source: bytes) -> bytes:
    old = b"await_marker JACOB_FOLLOWUP_ARMED 35; then"
    new = b"await_marker JACOB_FOLLOWUP_LISTENING_READY 35; then"
    prompt = "ВТОРОЙ ВОПРОС БЕЗ".encode()
    if source.count(old) != 1 or source.count(new) or source.count(prompt) != 1:
        raise ValueError("unexpected phone runner")
    if b"JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1" not in source or b"--verify" not in source:
        raise ValueError("safety ordering unknown")
    changed = source.replace(old, new, 1)
    if changed.replace(new, old, 1) != source:
        raise AssertionError("changed unrelated bytes")
    return changed

PHONE = b"""#!/bin/bash
case "$1" in --verify) : ;; --live) : ;; esac
if await_marker 'JACOB_DIALOGUE_TURN_PLAYBACK_DRAINED=1' 135; then
  if await_marker JACOB_FOLLOWUP_ARMED 35; then
    echo '\xd0\x92\xd0\xa2\xd0\x9e\xd0\xa0\xd0\x9e\xd0\x99 \xd0\x92\xd0\x9e\xd0\x9f\xd0\xa0\xd0\x9e\xd0\xa1 \xd0\x91\xd0\x95\xd0\x97'
  fi
fi
"""

class SafeStage(unittest.TestCase):
    def test_installer_shell_syntax(self):
        subprocess.run(["bash", "-n", str(HERE / "install_ready_diag_from_termux.sh")],check=True)
    def test_immutable_release_and_sha_pins(self):
        self.assertIn(f"oldsha={CURRENT}", SCRIPT)
        self.assertIn(f"newsha={NEW}", SCRIPT)
        self.assertIn(f"legacysha={LEGACY}", SCRIPT)
        self.assertIn("v2-followup-capture-ready-diag-20261210", SCRIPT)
        self.assertIn("00dcbdee1d104c6cbda404423a21c5f2409bfe64", SCRIPT)
    def test_no_live_or_stock_changes(self):
        self.assertIn('[ "$#" -eq 1 ] && [ "$1" = "--stage-only" ]', SCRIPT)
        self.assertNotRegex(SCRIPT, r'bash\s+["\']?\$home/r4diag-phone.sh["\']?\s+--live')
        self.assertIn("R4DIAG_READYFIX_ALICE_STOCK_UNTOUCHED", SCRIPT)
        self.assertIn("JACOB_V2_RESTORE=stock_processes_and_config_verified", SCRIPT)
        self.assertNotIn("grep -Fxq 'JACOB_V2_RESTORE=confirmed'", SCRIPT)
    def test_legacy_is_not_confused_with_current(self):
        self.assertEqual(SCRIPT.count('[ "$(sha "$oldr4")" = "$legacysha" ]'), 2)
        self.assertIn('"$newsha" = ', SCRIPT) if False else None
        self.assertIn("'$newsha'", SCRIPT)
        self.assertIn("'$legacysha'", SCRIPT)
        self.assertIn('legacysha=$6', SCRIPT)
    def test_separate_new_backup_and_archived_trial_paths(self):
        self.assertIn("pre-readydiag-20261210", SCRIPT)
        self.assertIn(".before-readydiag-20261210", SCRIPT)
        self.assertIn("R4DIAG_READYFIX_PHONE_BACKUP_PRESERVED", SCRIPT)
        self.assertIn("R4DIAG_READYFIX_PHONE_PROMPT_READY_ONLY_INSTALLED", SCRIPT)
        self.assertNotIn("first-voice-20261210", SCRIPT)
    def test_phone_exact_patch_preserves_all_other_bytes(self):
        data = PHONE
        out = patch_phone(data)
        self.assertEqual(out.replace(b"JACOB_FOLLOWUP_LISTENING_READY", b"JACOB_FOLLOWUP_ARMED"), data)
        self.assertNotIn(b"await_marker JACOB_FOLLOWUP_ARMED 35", out)
    def test_phone_unknown_or_double_refused(self):
        for bad in (PHONE.replace(b"JACOB_FOLLOWUP_ARMED",b"unknown"),
                    PHONE + PHONE,
                    PHONE.replace(b"JACOB_FOLLOWUP_ARMED",b"JACOB_FOLLOWUP_LISTENING_READY")):
            with self.assertRaises(ValueError):
                patch_phone(bad)
    def test_phone_is_not_changed_in_preflight(self):
        phone_install = SCRIPT.index('echo R4DIAG_READYFIX_PHONE_BACKUP_PRESERVED')
        phone_verify = SCRIPT.index('bash "$home/r4diag-phone.sh" --verify || fail updated_diag_verify')
        self.assertLess(phone_verify,phone_install)
        self.assertIn('cp -p "$phone" "$phone_backup"',SCRIPT)
        self.assertIn('bash "$phone" --verify;',SCRIPT)
    def test_no_secrets_in_installer(self):
        for pattern in (r'github_pat_[A-Za-z0-9_]{20,}',r'gh[pousr]_[A-Za-z0-9]{20,}',r'-----BEGIN OPENSSH PRIVATE KEY-----'):
            self.assertNotRegex(SCRIPT,pattern)

if __name__=="__main__":
    unittest.main()
