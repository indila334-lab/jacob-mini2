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
    pub fn push(&mut self, pcm: &[i16]) -> GateEvent {
        if self.active { return GateEvent::Active; }
        let level = Self::level(pcm);
        if self.calibrated < CALIBRATION_CHUNKS {
            self.baseline_sum = self.baseline_sum.saturating_add(level);
            self.calibrated += 1;
            return GateEvent::Calibrating;
        }
        let ambient = self.baseline_sum / CALIBRATION_CHUNKS as u64;
        let threshold = ambient.saturating_mul(NOISE_MULTIPLIER).max(MIN_ABSOLUTE_LEVEL);
        if level >= threshold { self.loud_streak += 1; }
        else { self.loud_streak = 0; }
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
    #[test] fn mute_or_permission_control_must_be_enforced_by_caller() {
        let mut g = FollowupGate::new();
        warm(&mut g, 1);
        assert_eq!(g.push(&chunk(20)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(20)), GateEvent::Listening);
        assert_eq!(g.push(&chunk(20)), GateEvent::SpeechStarted);
        // Gate only marks speech. It never grants microphone access by itself.
    }
}
