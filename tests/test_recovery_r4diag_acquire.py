"""Regression checks for G2 phone-only, fail-closed R4diag Rust acquisition."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "recovery" / "acquire_verified_r4diag_rust_to_phone.sh"
MANIFEST = ROOT / "inventory" / "expected_binary_hashes.json"


class RecoveryAcquisitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = SCRIPT.read_text(encoding="utf-8")
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def test_valid_bash(self):
        if shutil.which("bash") is None:
            self.skipTest("bash not installed on CI machine")
        result = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_both_expected_sha_pins_present(self):
        pins = {v["sha256"] for v in self.manifest["r4diag"]["components"]}
        seen = set(re.findall(r"\b[a-f0-9]{64}\b", self.text))
        self.assertTrue(seen.issubset(pins))
        self.assertEqual(len(seen), 2)

    def test_phone_only_never_remote(self):
        self.assertIn('dest="$HOME/jacob-recovery-r4diag"', self.text)
        self.assertNotRegex(self.text, r"(?m)^\s*(?:ssh|scp|rsync|adb)\b")
        self.assertNotIn("/data/opt/", self.text)
        self.assertNotIn("/dev/shm", self.text)

    def test_fail_closed_sha_check_and_no_overwrite(self):
        self.assertIn('if [ "$digest" != "$expected" ]; then', self.text)
        self.assertIn('G2_ERROR=download_hash_mismatch_', self.text)
        self.assertIn('G2_ERROR=destination_appeared_', self.text)
        self.assertIn('G2_ALREADY_VERIFIED=', self.text)

    def test_no_live_voice_or_secret_output(self):
        self.assertNotIn("--live", self.text)
        self.assertNotIn("client.json", self.text)
        self.assertNotIn("set -x", self.text)
        self.assertNotIn("cat ~/.ssh", self.text)


if __name__ == "__main__":
    unittest.main()
