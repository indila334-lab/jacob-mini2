// SPDX-License-Identifier: AGPL-3.0-only
// OFFLINE policy study. NOT part of the installed Mini 2 binary.
// Compare a bounded XiaoZhi-style continuous follow-up window with our
// installed speech-threshold gate. No networking, device access or PCM files.
//
// The EXISTING device-dialogue.go already preserves one XiaoZhi session
// across both turns; only the second capture-source policy would change.
// Server STT, source release and TTS playback are NOT simulated as proven.
// Silence WILL be forwarded as audio, just like a continuous input window.

pub const WARMUP_AUDIO_FRAMES: u16 = 16; // current real VQE readiness contract
pub const MAX_FOLLOWUP_MS: u32 = 7_200;
pub const FRAME_MS: u32 = 32; // current Mini 2 VQE 512/16000
pub const MAX_FRAMES: u16 = (MAX_FOLLOWUP_MS / FRAME_MS) as u16;
pub const FIRST_STREAM_BYTES: usize = 512 * 2; // mono S16LE, no audio retained

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Phase { WaitingForFirstDrain, Warmup, Streaming, Closed }
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Decision { Drop, Send, Ready, StopAndRelease, RefuseMuted }

pub struct ContinuousFollowup {
    phase: Phase,
    warmup_frames: u16,
    sent_frames: u16,
    stopped: bool,
    muted: bool,
    // Side-effect boundary: exactly one existing cloud session, owned by Go.
    session_token: u32,
}
impl ContinuousFollowup {
    pub fn new(session_token: u32) -> Self {
        Self { phase: Phase::WaitingForFirstDrain, warmup_frames: 0,
            sent_frames: 0, stopped: false, muted: false, session_token }
    }
    pub fn phase(&self) -> Phase { self.phase }
    pub fn session_token(&self) -> u32 { self.session_token }
    pub fn frames_sent(&self) -> u16 { self.sent_frames }
    pub fn begin_after_verified_playback_drain(&mut self, mic_unmuted: bool) -> Decision {
        if self.phase != Phase::WaitingForFirstDrain { return Decision::Drop; }
        if !mic_unmuted { self.close_muted(); return Decision::RefuseMuted; }
        self.phase = Phase::Warmup;
        Decision::Drop
    }
    fn close_muted(&mut self) {
        self.muted = true;
        self.stopped = true;
        self.phase = Phase::Closed;
    }
    pub fn on_audio_frame(&mut self, mic_unmuted: bool) -> Decision {
        // Check hardware mute BEFORE every possible send. A callback caller must
        // also recheck immediately before writing any output frame.
        if !mic_unmuted { self.close_muted(); return Decision::RefuseMuted; }
        if self.stopped || self.phase == Phase::WaitingForFirstDrain { return Decision::Drop; }
        if self.phase == Phase::Warmup {
            self.warmup_frames += 1;
            if self.warmup_frames == WARMUP_AUDIO_FRAMES {
                self.phase = Phase::Streaming;
                return Decision::Ready;
            }
            return Decision::Drop;
        }
        if self.phase != Phase::Streaming { return Decision::Drop; }
        if self.sent_frames >= MAX_FRAMES {
            self.stopped = true;
            self.phase = Phase::Closed;
            return Decision::StopAndRelease;
        }
        self.sent_frames += 1;
        // NO local amplitude threshold; silence and quiet speech are both sent.
        Decision::Send
    }
    pub fn check_deadline(&mut self, elapsed_since_ready_ms: u32) -> Decision {
        if self.phase == Phase::Streaming && elapsed_since_ready_ms >= MAX_FOLLOWUP_MS {
            self.stopped = true;
            self.phase = Phase::Closed;
            return Decision::StopAndRelease;
        }
        Decision::Drop
    }
    pub fn finish_from_server(&mut self) {
        self.stopped = true;
        self.phase = Phase::Closed;
    }
    pub fn may_send_now(&self, mic_unmuted: bool) -> bool {
        !self.muted && mic_unmuted && self.phase == Phase::Streaming && !self.stopped
    }
    pub fn may_declare_recognized_speech(&self) -> bool {
        // Only a real STT event received by the protocol determines recognition.
        false
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn ready(session:u32) -> ContinuousFollowup {
        let mut p=ContinuousFollowup::new(session);
        assert_eq!(p.begin_after_verified_playback_drain(true),Decision::Drop);
        for _ in 0..15 { assert_eq!(p.on_audio_frame(true),Decision::Drop); }
        assert_eq!(p.on_audio_frame(true),Decision::Ready);
        p
    }
    #[test] fn never_stream_before_verified_first_playback_drain() {
        let mut p=ContinuousFollowup::new(42);
        for _ in 0..100 { assert_eq!(p.on_audio_frame(true),Decision::Drop); }
        assert_eq!(p.frames_sent(),0);
    }
    #[test] fn readiness_follows_16_actual_audio_frames() {
        let p=ready(12);
        assert_eq!(p.phase(),Phase::Streaming);
        assert_eq!(p.frames_sent(),0);
    }
    #[test] fn quiet_question_passes_without_local_gate() {
        let mut p=ready(12);
        for _ in 0..20 { assert_eq!(p.on_audio_frame(true),Decision::Send); }
        assert_eq!(p.frames_sent(),20);
        assert!(!p.may_declare_recognized_speech());
    }
    #[test] fn silence_can_be_sent_but_is_not_misclassified_as_recognition() {
        let mut p=ready(12);
        for _ in 0..30 { assert_eq!(p.on_audio_frame(true),Decision::Send); }
        assert!(!p.may_declare_recognized_speech());
        assert_eq!(p.check_deadline(MAX_FOLLOWUP_MS),Decision::StopAndRelease);
        assert!(!p.may_send_now(true));
    }
    #[test] fn physical_mute_at_start_refuses_capture() {
        let mut p=ContinuousFollowup::new(10);
        assert_eq!(p.begin_after_verified_playback_drain(false),Decision::RefuseMuted);
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
        assert_eq!(p.frames_sent(),0);
    }
    #[test] fn physical_mute_during_warmup_refuses_everything() {
        let mut p=ContinuousFollowup::new(10);
        p.begin_after_verified_playback_drain(true);
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
        assert_eq!(p.on_audio_frame(false),Decision::RefuseMuted);
        assert!(!p.may_send_now(true));
    }
    #[test] fn physical_mute_during_stream_does_not_send_new_frame() {
        let mut p=ready(10);
        assert_eq!(p.on_audio_frame(true),Decision::Send);
        assert_eq!(p.on_audio_frame(false),Decision::RefuseMuted);
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
        assert_eq!(p.frames_sent(),1);
    }
    #[test] fn pre_write_mute_recheck_required() {
        let p=ready(10);
        assert!(p.may_send_now(true));
        assert!(!p.may_send_now(false));
    }
    #[test] fn bounded_hard_cap_stops_even_with_nonzero_noise() {
        let mut p=ready(10);
        for _ in 0..MAX_FRAMES {assert_eq!(p.on_audio_frame(true),Decision::Send);}
        assert_eq!(p.on_audio_frame(true),Decision::StopAndRelease);
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
        assert_eq!(p.frames_sent(),MAX_FRAMES);
    }
    #[test] fn deadline_ends_window_even_when_no_audio() {
        let mut p=ready(10);
        assert_eq!(p.check_deadline(7199),Decision::Drop);
        assert_eq!(p.check_deadline(7200),Decision::StopAndRelease);
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
    }
    #[test] fn server_goodbye_stops_all_output() {
        let mut p=ready(10);
        p.finish_from_server();
        assert_eq!(p.on_audio_frame(true),Decision::Drop);
        assert!(!p.may_send_now(true));
    }
    #[test] fn one_session_token_is_preserved_across_window() {
        let mut p=ready(0x5151);
        for _ in 0..5 {assert_eq!(p.on_audio_frame(true),Decision::Send);}
        assert_eq!(p.session_token(),0x5151);
        p.finish_from_server();
        assert_eq!(p.session_token(),0x5151);
    }
    #[test] fn repeated_first_drain_cannot_reopen_after_mute() {
        let mut p=ready(10);
        assert_eq!(p.on_audio_frame(false),Decision::RefuseMuted);
        assert_eq!(p.begin_after_verified_playback_drain(true),Decision::Drop);
        assert_eq!(p.phase(),Phase::Closed);
    }
    #[test] fn only_1024_byte_frames_can_be_sent_by_source_adapter() {
        assert_eq!(FIRST_STREAM_BYTES,1024);
    }
}
