#!/usr/bin/env python3
"""Offline R4diag vs R5 *notification* timing sensitivity, not physical telemetry.

Go's PCM packet size/manual-stop behavior is exercised by the companion Go
probe, compiled in both pinned versions. This models only READY -> phone.
Actual R4diag Termux runner and SSH latencies are not in the repository,
so there is deliberately NO invented measurement of R4 prompt latency.
"""
from pathlib import Path
import math
import unittest

ROOT=Path(__file__).resolve().parents[1]
R4_INSTALL=(ROOT/"r4diag/install_ready_diag_from_termux.sh").read_text()
R5_PHONE=(ROOT/"r5/run-r5-from-termux.sh").read_text()
R5_OBSERVER=(ROOT/"r5/ready-sideband.go").read_text()
R4_GO=(ROOT/"r5/auto-connector-r4diag.go").read_bytes()
REAL_R4=(ROOT/"connector/auto-connector.go").read_bytes()

# Synthetic virtual clock starts when the follow-up Rust process starts.
READY_MS=533                  # observed R5 second-turn READY in owner's log
FRAME_MS=60                   # Go/Opus packet cadence from pinned source
FALLBACK_FRAMES=120           # same pinned R4diag/R5 Go source
WINDOW_MS=FRAME_MS*FALLBACK_FRAMES


def first_poll_not_before(event_ms, period_ms, phase_ms=0, read_cost_ms=0):
    """Virtual model. Does not emulate actual network or phone scheduling."""
    if period_ms<=0 or not 0<=phase_ms<period_ms:
        raise ValueError("invalid virtual poll")
    k=max(0, math.ceil((event_ms-phase_ms)/period_ms))
    return phase_ms+k*period_ms+read_cost_ms


def frames_before_prompt(ready_ms, prompt_ms):
    # Model assumes PCM sending can start immediately after READY (worst-case
    # for prompt delay). Does NOT claim real sound is available at this instant.
    return min(FALLBACK_FRAMES,
               max(0, (prompt_ms-ready_ms)//FRAME_MS))


class CompareActualReadinessContracts(unittest.TestCase):
    def test_baseline_r4_waits_for_exact_followup_ready_in_log(self):
        # The real R4 phone runner is installed only on the owner's Termux;
        # this installer is the pinned one-marker transform used on it.
        self.assertIn('new=b"await_marker JACOB_FOLLOWUP_LISTENING_READY 35; then"',
                      R4_INSTALL)
        self.assertIn('old=b"await_marker JACOB_FOLLOWUP_ARMED 35; then"',
                      R4_INSTALL)

    def test_r5_adds_stderr_observer_and_sideband_read_poll(self):
        self.assertIn('if followup {marker="JACOB_FOLLOWUP_LISTENING_READY"}',
                      R5_OBSERVER)
        self.assertIn('w.publish()',R5_OBSERVER)
        self.assertIn('ready-turn-$turn',R5_PHONE)
        self.assertIn('WAITING)sleep 1',R5_PHONE)
        self.assertIn('if readiness 2 125;then',R5_PHONE)
        self.assertIn("ВТОРОЙ ВОПРОС БЕЗ",R5_PHONE)

    def test_only_one_go_transport_blob_is_used_by_both(self):
        # Current connector head is NOT the pinned R4diag; the actual
        # materialized R4diag blob is frozen in r5/auto-connector-r4diag.go.
        import hashlib
        # git blob ID is also independently verified in CI Go setup.
        body=b"blob "+str(len(R4_GO)).encode()+b"\x00"+R4_GO
        self.assertEqual(hashlib.sha1(body).hexdigest(),
                         "825ad137e1c15ca51f0cdfd2d52716ed566fee87")
        self.assertNotEqual(REAL_R4,R4_GO)  # prevent accidental use of HEAD
        self.assertIn(b"const autoAckInputMax=120",R4_GO)
        self.assertIn(b'"type":"listen","state":"stop"',R4_GO)

    def test_r5_one_second_poll_sensitivity_without_network(self):
        # Same event/source clock; one full R5 poll can consume <1s of
        # a 7.2s manual window, independent of any speech/amplitude gate.
        counts=[]
        for phase in range(1000):
            shown=first_poll_not_before(READY_MS,1000,phase)
            frames=frames_before_prompt(READY_MS,shown)
            counts.append(frames)
            self.assertLessEqual(shown-READY_MS,999)
            self.assertLessEqual(frames,16)
        print("SYNTH_TIMING R5_ready_ms=533 R5_poll_ms=1000 "
              f"frames_before_prompt_range={min(counts)}..{max(counts)} "
              f"frames_left_range={120-max(counts)}..{120-min(counts)}")
        print("SYNTH_TIMING R4_ready_event_ms=533 "
              "R4_phone_poll_period=NOT_AVAILABLE_IN_REPOSITORY")
        print("SYNTH_TIMING SSH_latency=UNMEASURED "
              "real_phone_prompt_timestamp=UNMEASURED")

    def test_long_unobserved_ssh_delay_is_not_ruled_out(self):
        shown=first_poll_not_before(READY_MS,1000,0,read_cost_ms=7000)
        self.assertEqual(frames_before_prompt(READY_MS,shown),120)
        # This is a counterfactual, NOT something the phone actually did.

if __name__=="__main__":
    unittest.main()
