#!/usr/bin/env python3
"""Offline regression for surgical R5 diagnostic overlay only."""
import importlib.util
import pathlib
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[2]
SPEC=importlib.util.spec_from_file_location("r5_stop_eof",ROOT/"r5/stop-eof-probe/prepare.py")
probe=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)

class StopEOFProbeTests(unittest.TestCase):
    def setUp(self):
        self.src=(ROOT/"r5/auto-connector-r4diag.go").read_text()
        self.baseline_test=(ROOT/"r5/auto-connector-r4diag_test.go").read_text()

    def test_exact_three_new_timestamps_and_perfect_rollback(self):
        changed=probe.inject(self.src)
        for k in ("LAST_OPUS_SENT_MS","INPUT_STOP_SENT_MS","BACKEND_READ_ERROR_MS"):
            self.assertIn('stamp("'+k[:-3]+'")',changed)
        self.assertEqual(probe.rollback(changed),self.src)
        self.assertEqual(changed.count('stamp("INPUT_STOP_SENT")'),1)
        self.assertEqual(changed.count('stamp("BACKEND_READ_ERROR")'),1)
        self.assertEqual(changed.count('stamp("LAST_OPUS_SENT")'),1)

    def test_no_double_instrumentation(self):
        with self.assertRaisesRegex(ValueError,"ALREADY_INSTRUMENTED"):
            probe.inject(probe.inject(self.src))

    def test_missing_anchor_must_refuse(self):
        damaged=self.src.replace('    mark("INPUT_STOP_SENT")\n','',1)
        with self.assertRaisesRegex(ValueError,"UNEXPECTED_BASELINE_ANCHOR"):
            probe.inject(damaged)

    def test_mock_server_success_and_eof_both_require_markers(self):
        t=probe.inject_tests(self.baseline_test)
        self.assertIn('"LAST_OPUS_SENT_MS="',t)
        self.assertIn('"INPUT_STOP_SENT_MS="',t)
        self.assertIn('"BACKEND_READ_ERROR_MS="',t)
        self.assertIn('"STT_MS="',t)
        self.assertEqual(t.count('"BACKEND_READ_ERROR_MS="'),1)
        self.assertEqual(t.count('"LAST_OPUS_SENT_MS="'),2)

    def test_inject_test_refuses_ambiguous_fixture(self):
        with self.assertRaisesRegex(ValueError,"TEST_ANCHOR_MISMATCH"):
            probe.inject_tests(self.baseline_test.replace('"BACKEND_UNEXPECTED_EVENT_KIND=error"', '"removed"',1))

    def test_distinct_temp_adapter_only_and_working_sources_unchanged(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            out=pathlib.Path(td)
            # Existing SHA-pinned materializer first creates temp Go files,
            # then the diagnostic overlay affects ONLY those files.
            probe.main(["prepare",str(ROOT),str(out)])
            final=(out/"main.go").read_text()
            self.assertIn('stamp("BACKEND_READ_ERROR")',final)
            self.assertIn('stamp("INPUT_STOP_SENT")',final)
            self.assertIn('stamp("LAST_OPUS_SENT")',final)
            self.assertIn('"STT_MS="',(out/"auto-connector_test.go").read_text())
            self.assertEqual((ROOT/"r5/auto-connector-r4diag.go").read_text(),self.src)
            self.assertEqual((ROOT/"connector/device-dialogue.go").read_text().count("func runDeviceDialogue()error"),1)
            self.assertEqual((ROOT/"r5/auto-connector-r4diag_test.go").read_text(),self.baseline_test)

if __name__=="__main__":
    unittest.main()
