// SPDX-License-Identifier: AGPL-3.0-only
// Follow-up speech-start policy. Pure, offline and testable without a microphone.
// Never retain speech or logs. Calling code owns a small rolling pre-roll buffer.
const CALIBRATION_CHUNKS: usize = 16;  // 512/16000 = 32 ms; about 0.5 s
const START_STREAK: usize = 3;         // 96 ms above ambient
const MIN_ABSOLUTE_LEVEL: u64 = 12;   // reject tiny quantization and DC noise
// VQE can raise the ambient floor; 4x suppressed real follow-up speech on Mini2.
// A 2x onset still requires 96 ms of sustained speech-like energy.
const NOISE_MULTIPLIER: u64 = 2;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GateEvent { Calibrating, Listening, SpeechStarted, Active }
#[derive(Debug, Default)]
pub struct FollowupGate {
    baseline_sum: u64,
    calibrated: usize,
    loud_streak: usize,
    active: bool,
    diag_calibration_min: Option<u64>,
    diag_calibration_max: u64,
    diag_listening_peak: u64,
    diag_listening_sum: u64,
    diag_listening_count: u64,
    diag_over_threshold: u64,
    diag_longest_streak: usize,
}
impl FollowupGate {
    pub fn new() -> Self { Self::default() }
    // Only the integer mean absolute amplitude leaves this method.
    // No PCM is kept by the gate.
    fn level(pcm: &[i16]) -> u64 {
        if pcm.is_empty() { return 0; }
        let sum: u64 = pcm.iter().map(|&s| (s as i32).unsigned_abs() as u64).sum();
        sum / pcm.len() as u64
    }
    // Aggregate volume only, no PCM samples, timestamps or speech content.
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
    pub fn push(&mut self, pcm: &[i16]) -> GateEvent {
        if self.active { return GateEvent::Active; }
        let level = Self::level(pcm);
        if self.calibrated < CALIBRATION_CHUNKS {
            self.diag_calibration_min = Some(self.diag_calibration_min.map_or(level, |x| x.min(level)));
            self.diag_calibration_max = self.diag_calibration_max.max(level);
            self.baseline_sum = self.baseline_sum.saturating_add(level);
            self.calibrated += 1;
            return GateEvent::Calibrating;
        }
        let ambient = self.baseline_sum / CALIBRATION_CHUNKS as u64;
        let threshold = ambient.saturating_mul(NOISE_MULTIPLIER).max(MIN_ABSOLUTE_LEVEL);
        self.diag_listening_peak = self.diag_listening_peak.max(level);
        self.diag_listening_sum = self.diag_listening_sum.saturating_add(level);
        self.diag_listening_count += 1;
        if level >= threshold {
            self.diag_over_threshold += 1;
            self.loud_streak += 1;
        } else { self.loud_streak = 0; }
        self.diag_longest_streak = self.diag_longest_streak.max(self.loud_streak);
        if self.loud_streak >= START_STREAK {
            self.active = true;
            return GateEvent::SpeechStarted;
        }
        GateEvent::Listening
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    const FRAME: usize = 512;
    fn chunk(n: i16) -> Vec<i16> { vec![n; FRAME] }
    fn warm(g: &mut FollowupGate, baseline: i16) {
        for _ in 0..CALIBRATION_CHUNKS { assert_eq!(g.push(&chunk(baseline)), GateEvent::Calibrating); }
    }
    #[test] fn silence_never_activates() {
        let mut g = FollowupGate::new();
        warm(&mut g, 0);
        for _ in 0..1000 { assert_eq!(g.push(&chunk(0)), GateEvent::Listening); }
    }
    #[test] fn noise_floor_does_not_trigger_speech() {
        let mut g = FollowupGate::new();
        warm(&mut g, 25);
        for _ in 0..100 { assert_eq!(g.push(&chunk(40)), GateEvent::Listening); }
        assert_eq!(g.push(&chunk(200)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(200)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(200)), GateEvent::SpeechStarted);
        assert_eq!(g.push(&chunk(0)), GateEvent::Active);
    }
    #[test] fn moderate_speech_over_realistic_ambient_activates() {
        let mut g = FollowupGate::new();
        warm(&mut g, 25);
        for _ in 0..2 {
            assert_eq!(g.push(&chunk(80)), GateEvent::Listening);
        }
        assert_eq!(g.push(&chunk(80)), GateEvent::SpeechStarted);
    }
    #[test] fn small_background_change_does_not_activate() {
        let mut g = FollowupGate::new();
        warm(&mut g, 25);
        for _ in 0..500 {
            assert_eq!(g.push(&chunk(40)), GateEvent::Listening);
        }
    }
    #[test] fn one_spike_never_activates() {
        let mut g = FollowupGate::new();
        warm(&mut g, 3);
        for _ in 0..50 {
            assert_eq!(g.push(&chunk(400)), GateEvent::Listening);
            assert_eq!(g.push(&chunk(2)), GateEvent::Listening);
        }
    }
    #[test] fn quiet_voice_above_adaptive_floor_activates() {
        let mut g = FollowupGate::new();
        warm(&mut g, 2);
        for _ in 0..2 { assert_eq!(g.push(&chunk(14)), GateEvent::Listening); }
        assert_eq!(g.push(&chunk(14)), GateEvent::SpeechStarted);
    }
    #[test] fn idle_telemetry_is_aggregated_and_does_not_change_gate() {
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
        assert_eq!(d[2], 52);
        assert_eq!(d[4], 80);
        assert_eq!(d[5], 0);
    }
    #[test] fn mute_or_permission_control_must_be_enforced_by_caller() {
        let mut g = FollowupGate::new();
        warm(&mut g, 1);
        assert_eq!(g.push(&chunk(20)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(20)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(20)), GateEvent::SpeechStarted);
        // Gate only marks speech. It never grants microphone access by itself.
    }
}
