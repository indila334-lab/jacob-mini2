#!/usr/bin/env python3
"""R4diag-ONLY, offline patch of pinned Pulsar frontend and follow-up Rust source.

Adds integer aggregate microphone levels BEFORE VQE and AFTER VQE. It does NOT
send PCM/speech to logs or files and does not change onset, audio, wake or stop
state. Only executed on a fresh materialized source tree during opt-in CI build.
"""
import pathlib
import subprocess
import sys

UPSTREAM_FRONTEND_BLOB="4d251b9918d8bbe4e0b9b43d579dfd6c63dd228f"
FOLLOWUP_CAPTURE_BLOB="0725a247926eadbdba7d9253553fef09ef7fcd92"

def git_blob(path):
    return subprocess.check_output(["git","hash-object",str(path)],text=True).strip()

def once(s,old,new):
    if s.count(old)!=1:
        raise ValueError(f"refuse unrecognized source anchor {old[:75]!r}: {s.count(old)}")
    return s.replace(old,new,1)

def frontend_patch(s):
    s=once(s,
"""    /// One per 32 ms FFT window while music analysis is on.
    Music(MusicFrame),""",
"""    /// Diagnostic-only aggregate levels from physical mic input and VQE output.
    /// No waveform data, timestamps, transcript, credentials or samples.
    Levels {
        epoch: VoiceEpoch,
        raw_mean: u32,
        raw_peak: u32,
        vqe_mean: u32,
        vqe_peak: u32,
    },
    /// One per 32 ms FFT window while music analysis is on.
    Music(MusicFrame),""")
    s=once(s,
"""            FrontendEvent::Audio { epoch, .. } | FrontendEvent::Command { epoch, .. } => {""",
"""            FrontendEvent::Audio { epoch, .. } |
            FrontendEvent::Levels { epoch, .. } |
            FrontendEvent::Command { epoch, .. } => {""")
    s=once(s,
"""fn processing(
    model: &'static Model,""",
"""// Count-only diagnostics on normalized f32 samples: u32 amplitude in s16 units.
fn diagnostic_level(samples: &[f32]) -> (u32,u32) {
    if samples.is_empty() { return (0,0); }
    let mut sum = 0u64;
    let mut peak = 0u32;
    for &x in samples {
        let v = (x.abs() * 32768.0).clamp(0.0,32768.0) as u32;
        sum += u64::from(v);
        peak = peak.max(v);
    }
    ((sum / samples.len() as u64) as u32, peak)
}

fn processing(
    model: &'static Model,""")
    s=once(s,
"""        let omni = eng.output(VQE_OMNI);
        if let Some(d) = omni""",
"""        let omni = eng.output(VQE_OMNI);
        if shared.stream.load(Relaxed) {
            let (raw_mean,raw_peak) = diagnostic_level(&mics);
            let (vqe_mean,vqe_peak) = omni.map(diagnostic_level).unwrap_or((0,0));
            let _ = tx.send(FrontendEvent::Levels {
                epoch, raw_mean, raw_peak, vqe_mean, vqe_peak,
            });
        }
        if let Some(d) = omni""")
    return s

def capture_patch(s):
    s=once(s,
"""    let mut preroll:VecDeque<Vec<i16>>=VecDeque::with_capacity(12);""",
"""    // Count-only hardware diagnostic across calibration and post-ready listening.
    let mut raw_cal_sum=0u64;
    let mut raw_cal_count=0u64;
    let mut raw_listen_sum=0u64;
    let mut raw_listen_count=0u64;
    let mut raw_listen_peak=0u32;
    let mut vqe_listen_sum=0u64;
    let mut vqe_listen_peak=0u32;
    let mut level_events=0u64;
    let mut preroll:VecDeque<Vec<i16>>=VecDeque::with_capacity(12);""")
    s=once(s,
"""                eprintln!("JACOB_FOLLOWUP_GATE_LONGEST_STREAK={}", d[6]);""",
"""                eprintln!("JACOB_FOLLOWUP_GATE_LONGEST_STREAK={}", d[6]);
                eprintln!("JACOB_FOLLOWUP_LEVEL_EVENTS={level_events}");
                eprintln!("JACOB_FOLLOWUP_RAW_CAL_MEAN={}", raw_cal_sum / raw_cal_count.max(1));
                eprintln!("JACOB_FOLLOWUP_RAW_LISTEN_MEAN={}", raw_listen_sum / raw_listen_count.max(1));
                eprintln!("JACOB_FOLLOWUP_RAW_LISTEN_PEAK={raw_listen_peak}");
                eprintln!("JACOB_FOLLOWUP_VQE_LISTEN_MEAN={}", vqe_listen_sum / raw_listen_count.max(1));
                eprintln!("JACOB_FOLLOWUP_VQE_LISTEN_PEAK={vqe_listen_peak}");""")
    s=once(s,
"""                match ev{
                    FrontendEvent::Audio{pcm,..}=>{""",
"""                match ev{
                    FrontendEvent::Levels{raw_mean,raw_peak,vqe_mean,vqe_peak,..}=>{
                        level_events+=1;
                        // Frontend emits Levels immediately BEFORE matching Audio.
                        // Calibration is defined by the count of consumed Audio frames.
                        if calibrated_events<16 {
                            raw_cal_sum=raw_cal_sum.saturating_add(u64::from(raw_mean));
                            raw_cal_count+=1;
                        } else {
                            raw_listen_sum=raw_listen_sum.saturating_add(u64::from(raw_mean));
                            raw_listen_count+=1;
                            raw_listen_peak=raw_listen_peak.max(raw_peak);
                            vqe_listen_sum=vqe_listen_sum.saturating_add(u64::from(vqe_mean));
                            vqe_listen_peak=vqe_listen_peak.max(vqe_peak);
                        }
                    }
                    FrontendEvent::Audio{pcm,..}=>{""")
    return s

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: rawdiag_overlay.py MATERIALIZED_FRONTEND.RS MATERIALIZED_CAPTURE.RS")
    front,cap=map(pathlib.Path,args[1:])
    if git_blob(front)!=UPSTREAM_FRONTEND_BLOB or git_blob(cap)!=FOLLOWUP_CAPTURE_BLOB:
        raise SystemExit("R4_RAWDIAG_REFUSED_UNKNOWN_SOURCE")
    f0,c0=front.read_text(),cap.read_text()
    f,c=frontend_patch(f0),capture_patch(c0)
    # Strictly observational: first, raw and post-VQE data remain in live RAM.
    assert "let _ = tx.send(FrontendEvent::Levels" in f
    assert "Duration::from_secs(30)" in c
    assert 'JACOB_FOLLOWUP_LISTENING_READY' in c
    assert "let mut gate=FollowupGate::new();" in c
    assert "if !unmuted()" in c
    front.write_text(f)
    cap.write_text(c)
    print("R4_RAWDIAG_PINNED_UPSTREAM_AND_CAPTURE=verified")
    print("R4_RAWDIAG_RAW_AND_VQE_LEVELS_ONLY=yes")
    print("R4_RAWDIAG_WAKE_GATE_STOP_UNMODIFIED=yes")
    print("R4_RAWDIAG_NO_DEVICE_ACTION=yes")

if __name__=="__main__":
    main(sys.argv)
