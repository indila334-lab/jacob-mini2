#!/usr/bin/env python3
"""Offline-only R4diag follow-up gate amplitude telemetry patch.

This changes NO speech-onset decision or timings. Installs nothing.
Input: a checked-out public jacob-mini2/followup directory with exact pinned
blob hashes; output: modified source files for a separate, isolated CI build.
Only integer aggregate levels are emitted on idle. No PCM/transcript/secret logs.
"""
import pathlib
import subprocess
import sys

GATE_BLOB = "272d75355c7909debe5ee406cad2bd9351a796a7"
CAPTURE_BLOB = "e23f7d96719eb548a43b21cdc00f22d49619eb92"

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"source anchor count != 1: {old[:80]!r}")
    return text.replace(old, new, 1)

def git_blob(path):
    return subprocess.check_output(["git", "hash-object", str(path)], text=True).strip()

def patch_gate(source):
    text = source
    text = replace_once(text,
        "    active: bool,\n}",
        """    active: bool,
    diag_calibration_min: Option<u64>,
    diag_calibration_max: u64,
    diag_listening_peak: u64,
    diag_listening_sum: u64,
    diag_listening_count: u64,
    diag_over_threshold: u64,
    diag_longest_streak: usize,
}""")
    text = replace_once(text,
        "            self.baseline_sum = self.baseline_sum.saturating_add(level);",
        """            self.diag_calibration_min = Some(self.diag_calibration_min.map_or(level, |x| x.min(level)));
            self.diag_calibration_max = self.diag_calibration_max.max(level);
            self.baseline_sum = self.baseline_sum.saturating_add(level);""")
    text = replace_once(text,
        "        if level >= threshold { self.loud_streak += 1; }\n        else { self.loud_streak = 0; }",
        """        self.diag_listening_peak = self.diag_listening_peak.max(level);
        self.diag_listening_sum = self.diag_listening_sum.saturating_add(level);
        self.diag_listening_count += 1;
        if level >= threshold {
            self.diag_over_threshold += 1;
            self.loud_streak += 1;
        } else { self.loud_streak = 0; }
        self.diag_longest_streak = self.diag_longest_streak.max(self.loud_streak);""")
    text = replace_once(text,
        "    pub fn push(&mut self, pcm: &[i16]) -> GateEvent {",
        """    // Aggregate volume only; NOT audio, transcripts, timestamps or raw samples.
    // These are observables, NOT evidence that a human spoke.
    pub fn diagnostic_levels(&self) -> [u64; 7] {
        let baseline = self.baseline_sum / (self.calibrated.max(1) as u64);
        [
            self.diag_calibration_min.unwrap_or(0),
            self.diag_calibration_max,
            baseline,
            self.diag_listening_sum / self.diag_listening_count.max(1),
            self.diag_listening_peak,
            self.diag_over_threshold,
            self.diag_longest_streak as u64,
        ]
    }
    pub fn push(&mut self, pcm: &[i16]) -> GateEvent {""")
    text = replace_once(text,
        "    #[test] fn mute_or_permission_control_must_be_enforced_by_caller() {",
        """    #[test] fn idle_telemetry_is_aggregated_and_does_not_change_gate() {
        let mut g = FollowupGate::new();
        warm(&mut g, 25);
        for x in [30, 60, 30, 90] {
            assert_eq!(g.push(&chunk(x)), GateEvent::Listening);
        }
        assert_eq!(g.diagnostic_levels(), [25, 25, 25, 52, 90, 2, 1]);
    }
    #[test] fn contaminated_calibration_reproduces_missed_onset() {
        let mut g = FollowupGate::new();
        for n in 0..16 {
            let level = if n < 8 { 80 } else { 25 };
            assert_eq!(g.push(&chunk(level)), GateEvent::Calibrating);
        }
        for _ in 0..25 {
            assert_eq!(g.push(&chunk(80)), GateEvent::Listening);
        }
        let d = g.diagnostic_levels();
        assert_eq!(d[2], 52);   // mixed 80/25 levels produce 52 mean
        assert_eq!(d[4], 80);   // speech signal remains below 104 threshold
        assert_eq!(d[5], 0);
    }
    #[test] fn mute_or_permission_control_must_be_enforced_by_caller() {""")
    return text

def patch_capture(source):
    text = replace_once(source,
        "    h.set_streaming(true);",
        """    let stream_start = Instant::now();
    h.set_streaming(true);""")
    text = replace_once(text,
        "                GateEvent::Calibrating=>calibrated_events+=1,",
        """                GateEvent::Calibrating=>{
                    calibrated_events+=1;
                    // READY only after actual 16th hardware Audio frame was consumed.
                    // The preceding ARMED event only means capture startup.
                    if calibrated_events == 16 {
                        eprintln!("JACOB_FOLLOWUP_READY_AFTER_MS={}", stream_start.elapsed().as_millis());
                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                    }
                },""")
    return replace_once(text,
        '                eprintln!("JACOB_FOLLOWUP_DIAG_LISTENING_EVENTS={listening_events}");',
        """                eprintln!("JACOB_FOLLOWUP_DIAG_LISTENING_EVENTS={listening_events}");
                let d = gate.diagnostic_levels();
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MIN={}", d[0]);
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MAX={}", d[1]);
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MEAN={}", d[2]);
                eprintln!("JACOB_FOLLOWUP_GATE_LISTEN_MEAN={}", d[3]);
                eprintln!("JACOB_FOLLOWUP_GATE_LISTEN_PEAK={}", d[4]);
                eprintln!("JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD={}", d[5]);
                eprintln!("JACOB_FOLLOWUP_GATE_LONGEST_STREAK={}", d[6]);""")

def main(argv):
    if len(argv) != 2:
        raise SystemExit("usage: patch.py /path/to/checked-out-public/followup")
    folder = pathlib.Path(argv[1]).resolve()
    gate = folder / "followup_gate.rs"
    capture = folder / "jacob_followup_capture.rs"
    if git_blob(gate) != GATE_BLOB or git_blob(capture) != CAPTURE_BLOB:
        raise SystemExit("R4_PROBE_SOURCE_BLOB_MISMATCH: refusing unknown source")
    g_old, c_old = gate.read_text(), capture.read_text()
    g_new, c_new = patch_gate(g_old), patch_capture(c_old)
    # Algorithm must still have the exact 2x/3-frame onset rules.
    assert "const NOISE_MULTIPLIER: u64 = 2;" in g_new
    assert "const START_STREAK: usize = 3;" in g_new
    assert "if self.loud_streak >= START_STREAK" in g_new
    assert "Duration::from_secs(30)" in c_new
    assert "JACOB_FOLLOWUP_WAKE_RECOVERY" in c_new
    gate.write_text(g_new)
    capture.write_text(c_new)
    print("R4_PROBE_PINNED_SOURCES=verified")
    print("R4_PROBE_GATE_DECISION=unchanged")
    print("R4_PROBE_IDLE_SCALARS_ONLY=7")
    print("R4_PROBE_NO_DEVICE_ACTION=confirmed")

if __name__ == "__main__":
    main(sys.argv)
