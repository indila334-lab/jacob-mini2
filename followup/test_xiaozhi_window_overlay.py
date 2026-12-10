#!/usr/bin/env python3
"""Offline validation of optional continuous-window R4diag materialization."""
import importlib.util
from pathlib import Path
import unittest

here=Path(__file__).parent
spec=importlib.util.spec_from_file_location("window",here/"xiaozhi_window_overlay.py")
window=importlib.util.module_from_spec(spec)
spec.loader.exec_module(window)
SOURCE=(here/"jacob_followup_capture.rs").read_text()

class SourceWindowStudy(unittest.TestCase):
    def test_exact_pinned_source(self):
        self.assertIn("JACOB_FOLLOWUP_ARMED",SOURCE)
        self.assertNotIn("JACOB_FOLLOWUP_OPEN_WINDOW_NO_LOCAL_GATE",SOURCE)
    def test_change_only_ready_and_listening_case(self):
        out=window.patch(SOURCE)
        self.assertEqual(out.replace(window.NEW_READY,window.OLD_READY,1).replace(
            window.NEW_LISTEN,window.OLD_LISTEN,1),SOURCE)
    def test_refuse_second_patch(self):
        with self.assertRaises(ValueError):window.patch(window.patch(SOURCE))
    def test_no_voice_gate_blocking_stream(self):
        out=window.patch(SOURCE)
        self.assertIn("GateEvent::Listening=>{\n",out)
        self.assertIn("active=true;",out)
        self.assertIn("JACOB_FOLLOWUP_OPEN_WINDOW_NO_LOCAL_GATE",out)
        self.assertNotIn("GateEvent::Listening=>listening_events+=1",out)
    def test_warmup_buffer_discarded(self):
        out=window.patch(SOURCE)
        self.assertIn("preroll.clear();",out)
        self.assertLess(out.index("JACOB_FOLLOWUP_LISTENING_READY"),out.index("JACOB_FOLLOWUP_OPEN_WINDOW_NO_LOCAL_GATE"))
    def test_mute_and_release_guards_unchanged(self):
        out=window.patch(SOURCE)
        for anchor in ("fn unmuted()","if !unmuted(){return Err(\"mic muted\");}",
            "write_chunk(&mut ack,SOURCE_RECEIPT,unmuted,Duration::from_secs(2))"):
            self.assertEqual(SOURCE.count(anchor),out.count(anchor))
    def test_no_new_network_or_firmware_commands(self):
        out=window.patch(SOURCE)
        for bad in ("reqwest::","websocket::","quasar_launcher2","systemctl","reboot"):
            self.assertNotIn(bad,out)
    def test_idempotent_guards_fail_on_unknown_sources(self):
        with self.assertRaises(ValueError):window.patch(SOURCE.replace(window.OLD_LISTEN,"unknown",1))
        with self.assertRaises(ValueError):window.patch(SOURCE.replace(window.OLD_READY,"unknown",1))

if __name__=="__main__":
    unittest.main()
