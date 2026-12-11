#!/usr/bin/env python3
"""Build-only, exact-chain R4 Mini2 6-channel ALSA diagnostic.

Run ONLY after rawdiag_overlay.py has patched the materialized frontend and
follow-up Rust capture. Emits aggregate levels of 4 PDM mic lanes and 2
speaker-reference lanes, no samples, transcripts or recordings. This never
executes or edits anything on the physical device.
"""
from pathlib import Path
import subprocess
import sys
import hashlib

# The upstream audio source was independently SHA-pinned by rawdiag_overlay.py.
# Require its exact resulting anchors rather than guessing another revision.
FRONT_REQ=(
    "fn diagnostic_level(samples: &[f32]) -> (u32,u32)",
    "FrontendEvent::Levels {",
    "let (raw_mean,raw_peak) = diagnostic_level(&mics);",
    "let (vqe_mean,vqe_peak) = omni.map(diagnostic_level).unwrap_or((0,0));",
    "        if shared.stream.load(Relaxed) {",
    "let omni = eng.output(VQE_OMNI);",
)
CAP_REQ=(
    "FrontendEvent::Levels{raw_mean,raw_peak,vqe_mean,vqe_peak,..}=>{",
    "eprintln!(\"JACOB_FOLLOWUP_RAW_LISTEN_MEAN={}\", raw_listen_sum / raw_listen_count.max(1));",
    "let mut level_events=0u64;",
)
def one(s,a,b):
    if s.count(a)!=1:
        raise ValueError(f"source mismatch: {a[:80]!r} seen {s.count(a)} times")
    return s.replace(a,b,1)

def front_patch(s):
    # Levels appears twice by design: once in the enum declaration and once
    # at its send site. Other anchors must remain unique.
    for anchor in FRONT_REQ:
        expected = 2 if anchor == "FrontendEvent::Levels {" else 1
        if s.count(anchor) != expected:
            raise ValueError(f"rawdiag frontend anchor count {s.count(anchor)} not {expected}: {anchor[:65]}")
    s=one(s,
'''        vqe_peak: u32,
    },''',
'''        vqe_peak: u32,
        channel_mean: [u32; 6],
        channel_peak: [u32; 6],
    },''')
    s=one(s,
'''fn processing(
    model: &'static Model,''',
'''// Mini2: physical capture "default" is 48kHz S16, six interleaved lanes.
 // Lanes 0..3 are PDM microphones, 4..5 are speaker reference channels.
 // Numerics are unsigned 16-bit mean absolute amplitude and peak only.
fn per_channel_levels(input: &[i16], channels: usize) -> ([u32; 6], [u32; 6]) {
    let mut total=[0u64;6];
    let mut peak=[0u32;6];
    if channels!=6 || input.len()%6!=0 || input.is_empty(){return ([0;6],[0;6]);}
    for frame in input.chunks_exact(6) {
        for lane in 0..6 {
            let a=u32::from(frame[lane].unsigned_abs());
            total[lane]+=u64::from(a);
            peak[lane]=peak[lane].max(a);
        }
    }
    let frames=(input.len()/6) as u64;
    let mean=std::array::from_fn(|lane| (total[lane]/frames) as u32);
    (mean,peak)
}

fn processing(
    model: &'static Model,''')
    s=one(s,
'''            let (raw_mean,raw_peak) = diagnostic_level(&mics);
            let (vqe_mean,vqe_peak) = omni.map(diagnostic_level).unwrap_or((0,0));
            let _ = tx.send(FrontendEvent::Levels {
                epoch, raw_mean, raw_peak, vqe_mean, vqe_peak,
            });''',
'''            let (raw_mean,raw_peak) = diagnostic_level(&mics);
            let (vqe_mean,vqe_peak) = omni.map(diagnostic_level).unwrap_or((0,0));
            let (channel_mean,channel_peak) = per_channel_levels(&input,nch);
            let _ = tx.send(FrontendEvent::Levels {
                epoch, raw_mean, raw_peak, vqe_mean, vqe_peak,
                channel_mean, channel_peak,
            });''')
    return s

def cap_patch(s):
    if not all(s.count(x)==1 for x in CAP_REQ):
        raise ValueError("materialized capture lacks the exact rawdiag anchors")
    s=one(s,
'''    let mut level_events=0u64;''',
'''    let mut level_events=0u64;
    let mut per_channel_means=[0u64;6];
    let mut per_channel_peaks=[0u32;6];
    let mut per_channel_events=0u64;
    // Number of 32ms post-READY frames on each physical input channel whose
    // mean abs amplitude is >=100 S16 units. Not a speech detector.
    let mut per_channel_above100=[0u64;6];''')
    s=one(s,
'''                eprintln!("JACOB_FOLLOWUP_VQE_LISTEN_PEAK={vqe_listen_peak}");''',
'''                eprintln!("JACOB_FOLLOWUP_VQE_LISTEN_PEAK={vqe_listen_peak}");
                for lane in 0..6 {
                    let mean=per_channel_means[lane]/per_channel_events.max(1);
                    let peak=per_channel_peaks[lane];
                    let over=per_channel_above100[lane];
                    eprintln!("JACOB_FOLLOWUP_ALSA_CH{lane}_LISTEN_MEAN={mean}");
                    eprintln!("JACOB_FOLLOWUP_ALSA_CH{lane}_LISTEN_PEAK={peak}");
                    eprintln!("JACOB_FOLLOWUP_ALSA_CH{lane}_FRAMES_ABOVE100={over}");
                }
                eprintln!("JACOB_FOLLOWUP_ALSA_LISTEN_EVENTS={per_channel_events}");''')
    s=one(s,
'''FrontendEvent::Levels{raw_mean,raw_peak,vqe_mean,vqe_peak,..}=>{''',
'''FrontendEvent::Levels{raw_mean,raw_peak,vqe_mean,vqe_peak,channel_mean,channel_peak,..}=>{''')
    s=one(s,
'''                            vqe_listen_peak=vqe_listen_peak.max(vqe_peak);
                        }
                    }''',
'''                            vqe_listen_peak=vqe_listen_peak.max(vqe_peak);
                            per_channel_events+=1;
                            for lane in 0..6 {
                                per_channel_means[lane]=per_channel_means[lane].saturating_add(u64::from(channel_mean[lane]));
                                per_channel_peaks[lane]=per_channel_peaks[lane].max(channel_peak[lane]);
                                if channel_mean[lane]>=100 {per_channel_above100[lane]+=1;}
                            }
                        }
                    }''')
    return s

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: channel_diag_overlay.py RAWDIAG_FRONTEND.rs RAWDIAG_CAPTURE.rs")
    front,cap=map(Path,args[1:])
    if not front.is_file() or not cap.is_file() or front.is_symlink() or cap.is_symlink():
        raise SystemExit("R4_CHANNELDIAG_REFUSED_UNKNOWN_PATH")
    f0,c0=front.read_text(),cap.read_text()
    f,c=front_patch(f0),cap_patch(c0)
    if f.count("channel_mean, channel_peak,")!=1 or c.count("per_channel_events+=1;")!=1:
        raise AssertionError("incorrect materialized channel diagnostic")
    if c.count("if !unmuted()")!=c0.count("if !unmuted()"):
        raise AssertionError("hardware mute guard changed")
    if "JACOB_FOLLOWUP_LISTENING_READY" not in c:
        raise AssertionError("ready receipt lost")
    front.write_text(f)
    cap.write_text(c)
    print("R4_CHANNELDIAG_ALSA_6_LANES_NUMERIC_ONLY=yes")
    print("R4_CHANNELDIAG_RAW_VQE_AND_GATE_UNCHANGED=yes")
    print("R4_CHANNELDIAG_NO_DEVICE_ACTION=yes")
if __name__=="__main__":
    main(sys.argv)
