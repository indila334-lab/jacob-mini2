#!/usr/bin/env python3
"""No-device safety and exact source-diff tests for second-turn local gate removal."""
import importlib.util
import pathlib
import unittest

here=pathlib.Path(__file__).parent
def load(n,filename):
    spec=importlib.util.spec_from_file_location(n,here/filename)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
base=(here/"jacob_followup_capture.rs").read_text()
raw=load("rawdiag","rawdiag_overlay.py")
channels=load("channels","channel_diag_overlay.py")
nogate=load("nogate","no_gate_after_ready_overlay.py")
pinned=channels.cap_patch(raw.capture_patch(base))
patch=nogate.patch(pinned)

class NoVolumeGateTest(unittest.TestCase):
 def test_original_six_channel_source_unchanged(self):
  self.assertNotIn("JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE",pinned)
  self.assertIn("JACOB_FOLLOWUP_ALSA_CH{lane}_LISTEN_MEAN",patch)
 def test_inverse_patch_exact_two_fragments(self):
  self.assertEqual(patch.replace(nogate.READY_NEW,nogate.READY,1).replace(
     nogate.LISTEN_NEW,nogate.LISTEN,1),pinned)
 def test_repeated_patch_fails(self):
  with self.assertRaises(ValueError):nogate.patch(patch)
 def test_unknown_precalibration_source_fails(self):
  with self.assertRaises(ValueError):nogate.patch(base)
 def test_first_postready_pcm_fires_without_threshold(self):
  start=patch.index("GateEvent::Listening=>{")
  end=patch.index("GateEvent::SpeechStarted=>{",start)
  branch=patch[start:end]
  self.assertIn("active=true;",branch)
  self.assertIn("submit(&tx,&mut total,&samples)?;",branch)
  self.assertNotIn(">= threshold",branch)
  self.assertNotIn("loud_streak",branch)
  self.assertIn("JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE",branch)
  # This new activation deliberately inherits the old speech 22s deadline.
  self.assertEqual(patch.count("Duration::from_secs(22)"),pinned.count("Duration::from_secs(22)")+1)
 def test_ready_still_after_16_captured_frames(self):
  self.assertIn("if calibrated_events == 16",patch)
  self.assertIn("JACOB_FOLLOWUP_LISTENING_READY",patch)
  self.assertIn("preroll.clear();",patch)
 def test_physical_gpio_remains_enforced_in_capture_and_write(self):
  for m in ['if !unmuted(){return Err("mic muted or unknown");}',
            'if !unmuted(){return Err("mic muted");}',
            'if !unmuted(){return Err("mic muted before end");}',
            'if !allowed(){return Err("mic muted during output");}']:
   self.assertEqual(pinned.count(m),patch.count(m))
 def test_source_release_ack_and_budgets_unchanged(self):
  for m in ["JACOB_SOURCE_RELEASED_V1","Duration::from_secs(60)",
            "Duration::from_secs(45)",
            "JACOB_FOLLOWUP_WAKE_RECOVERY","write_until_stop("]:
   self.assertEqual(pinned.count(m),patch.count(m))
 def test_no_new_network_or_system_controls(self):
  for m in ["websocket::","reqwest::","killall","quasar_launcher2",
            "systemctl","reboot","set_mic_gain(","set_detection(true)"]:
   self.assertNotIn(m,patch)
 def test_six_lanes_and_calibration_unchanged(self):
  for m in ["per_channel_events+=1;","JACOB_FOLLOWUP_ALSA_CH{lane}_LISTEN_MEAN",
            "JACOB_FOLLOWUP_GATE_CAL_MEAN","let mut gate=FollowupGate::new();"]:
   self.assertEqual(pinned.count(m),patch.count(m))
 def test_reject_ambiguous_marker(self):
  with self.assertRaises(ValueError):nogate.patch(pinned+nogate.LISTEN)
 def test_unique_new_receipt(self):
  self.assertEqual(patch.count("JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE"),1)
if __name__=="__main__":
    unittest.main()
