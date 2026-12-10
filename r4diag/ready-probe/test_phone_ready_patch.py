#!/usr/bin/env python3
"""Offline synthetic regression cases; no real phone/device or network."""
import importlib.util
import pathlib
import tempfile
import unittest

here = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("phone_ready_patch", here / "phone_ready_patch.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

BASE = (
    b"#!/bin/bash\n"
    b"if [ \"$1\" = --verify ]; then :; fi\n"
    b"if [ \"$1\" = --live ]; then\n"
    b" echo R4DIAG_WAITING_FOR_FIRST_MIC\n"
    b" grep -Fxq JACOB_STREAM_WAKE /trial/controller.log\n"
    b" while ! grep -Fxq JACOB_FOLLOWUP_ARMED /trial/controller.log; do sleep 0.1; done\n"
    + " echo 'ВТОРОЙ ВОПРОС БЕЗ «АЛИСА»'\n".encode()
    + b"fi\n"
)

class ReadyPromptTest(unittest.TestCase):
    def test_exact_ready_swap(self):
        new = module.patch(BASE)
        self.assertIn(b"JACOB_FOLLOWUP_LISTENING_READY", new)
        self.assertNotIn(b"JACOB_FOLLOWUP_ARMED", new)
        self.assertEqual(new.replace(module.NEW, module.OLD), BASE)
        self.assertIn(b"JACOB_STREAM_WAKE", new)
        self.assertIn(b"--verify", new)

    def test_armed_is_not_ready(self):
        original = BASE.decode()
        updated = module.patch(BASE).decode()
        self.assertIn("grep -Fxq JACOB_FOLLOWUP_ARMED", original)
        self.assertNotIn("grep -Fxq JACOB_FOLLOWUP_ARMED", updated)
        self.assertIn("grep -Fxq JACOB_FOLLOWUP_LISTENING_READY", updated)

    def test_ambiguous_marker_refused(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            module.patch(BASE + b"# JACOB_FOLLOWUP_ARMED\n")

    def test_marker_in_echo_not_a_wait_refused(self):
        broken = BASE.replace(b"while ! grep -Fxq JACOB_FOLLOWUP_ARMED /trial/controller.log; do sleep 0.1; done", b"echo JACOB_FOLLOWUP_ARMED")
        with self.assertRaisesRegex(ValueError, "readiness wait"):
            module.patch(broken)

    def test_no_marker_refused(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            module.patch(BASE.replace(module.OLD, b"UNKNOWN"))

    def test_no_prompt_refused(self):
        with self.assertRaisesRegex(ValueError, "prompt anchor"):
            module.patch(BASE.replace(module.PROMPT, b"NO SECOND PROMPT"))

    def test_double_patch_refused(self):
        with self.assertRaisesRegex(ValueError, "ready marker"):
            module.patch(BASE + b"JACOB_FOLLOWUP_LISTENING_READY\n")

    def test_other_critical_anchors_refused(self):
        with self.assertRaisesRegex(ValueError, "control anchors"):
            module.patch(BASE.replace(b"JACOB_STREAM_WAKE", b"OTHER_EVENT"))

    def test_review_artifact_is_separate_and_non_executable(self):
        with tempfile.TemporaryDirectory() as td:
            src = pathlib.Path(td) / "old.sh"
            dst = pathlib.Path(td) / "review.sh"
            src.write_bytes(BASE)
            module.main(["prog", str(src), str(dst)])
            self.assertEqual(src.read_bytes(), BASE)
            self.assertEqual(dst.read_bytes(), module.patch(BASE))
            self.assertEqual(dst.stat().st_mode & 0o777, 0o600)

if __name__ == "__main__":
    unittest.main()
