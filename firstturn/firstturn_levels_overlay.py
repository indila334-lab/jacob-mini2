#!/usr/bin/env python3
"""Build-only Mini2 *first-turn* physical ALSA mic-level diagnostic.

Exact source + upstream blob pins. No change to wake, PCM, GPIO, capture,
source-stop receipt, Go, cloud protocol or speaker behavior. No audio samples,
raw PCM, transcripts, identifiers, network messages or timestamps are logged.
Post-wake phase groups are determined by RECEIVED events (~32 ms each).
"""
import pathlib
import subprocess
import sys

UPSTREAM_FRONTEND_BLOB="4d251b9918d8bbe4e0b9b43d579dfd6c63dd228f"
FIRST_SOURCE_BLOB="dbded244e8574c4a33c89182af517d8a10f343c6"

def git_blob(p):
    return subprocess.check_output(["git","hash-object",str(p)],text=True).strip()

def once(s,old,new):
    n=s.count(old)
    if n!=1:
        raise ValueError(f"refuse unrecognized source anchor {old[:80]!r}: {n}")
    return s.replace(old,new,1)

def frontend_patch(s):
    s=once(s,
"""    /// One per 32 ms FFT window while music analysis is on.
    Music(MusicFrame),""",
"""    /// Diagnostic-only numeric levels of 6 ALSA lanes and VQE output.
    /// No waveform, transcript, credentials or sample storage.
    Levels {
        epoch: VoiceEpoch,
        channel_mean: [u32; 6],
        channel_peak: [u32; 6],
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
"""// Signed16 absolute levels from 6-channel physical ALSA capture.
// Mini2 lanes 0–3=PDM microphones and 4–5=speaker reference channels.
// Never return or store the input samples outside this synchronous function.
fn jacob_firstturn_six_lane_levels(input: &[i16], nch: usize)->([u32;6],[u32;6]){
    if nch!=6 || input.is_empty() || input.len()%nch!=0{return ([0;6],[0;6]);}
    let mut sums=[0u64;6];let mut peaks=[0u32;6];
    for frame in input.chunks_exact(6){
        for lane in 0..6{
            let amplitude=u32::from(frame[lane].unsigned_abs());
            sums[lane]=sums[lane].saturating_add(u64::from(amplitude));
            peaks[lane]=peaks[lane].max(amplitude);
        }
    }
    let frames=(input.len()/6) as u64;
    let means=std::array::from_fn(|lane| (sums[lane]/frames) as u32);
    (means,peaks)
}
fn jacob_firstturn_vqe_level(output:Option<&[f32]>)->(u32,u32){
    let Some(xs)=output else{return (0,0)};
    if xs.is_empty(){return (0,0)}
    let mut sum=0u64;let mut peak=0u32;
    for &x in xs{
        let a=(x.abs()*32768.0).clamp(0.0,32768.0) as u32;
        sum=sum.saturating_add(u64::from(a));
        peak=peak.max(a);
    }
    ((sum/xs.len() as u64) as u32,peak)
}

fn processing(
    model: &'static Model,""")
    s=once(s,
"""        let omni = eng.output(VQE_OMNI);
        if let Some(d) = omni""",
"""        let omni = eng.output(VQE_OMNI);
        // MUST run before wake is detected, unlike the second-turn probe.
        // Streaming is not enabled until the spotter emits Wake; this event
        // is numeric-only and does not change the audio ring or wake behavior.
        let (channel_mean,channel_peak)=jacob_firstturn_six_lane_levels(&input,nch);
        let (vqe_mean,vqe_peak)=jacob_firstturn_vqe_level(omni);
        let _ = tx.send(FrontendEvent::Levels {
            epoch,channel_mean,channel_peak,vqe_mean,vqe_peak,
        });
        if let Some(d) = omni""")
    return s

def source_patch(s):
    s=once(s,
"""struct OnCaptureExit<F: FnOnce()>(Option<F>);""",
"""// Entirely numeric per-phase telemetry; no sampled audio or utterances.
#[derive(Default)]
struct FirstMicPhase {
    events:u64,
    mean_sums:[u64;6],
    peaks:[u32;6],
    above100:[u64;6],
    vqe_sum:u64,
    vqe_peak:u32,
}
impl FirstMicPhase{
    fn push(&mut self,mean:[u32;6],peak:[u32;6],vqe_mean:u32,vqe_peak:u32){
        self.events+=1;
        for i in 0..6{
            self.mean_sums[i]=self.mean_sums[i].saturating_add(u64::from(mean[i]));
            self.peaks[i]=self.peaks[i].max(peak[i]);
            if mean[i]>=100{self.above100[i]+=1}
        }
        self.vqe_sum=self.vqe_sum.saturating_add(u64::from(vqe_mean));
        self.vqe_peak=self.vqe_peak.max(vqe_peak);
    }
    fn report(&self,phase:&str){
        let n=self.events.max(1);
        eprintln!("JACOB_FIRSTMIC_{phase}_EVENTS={}",self.events);
        eprintln!("JACOB_FIRSTMIC_{phase}_VQE_MEAN={}",self.vqe_sum/n);
        eprintln!("JACOB_FIRSTMIC_{phase}_VQE_PEAK={}",self.vqe_peak);
        for lane in 0..6{
            let mean=self.mean_sums[lane]/n;
            let peak=self.peaks[lane];
            let above=self.above100[lane];
            eprintln!("JACOB_FIRSTMIC_{phase}_CH{lane}_MEAN={mean}");
            eprintln!("JACOB_FIRSTMIC_{phase}_CH{lane}_PEAK={peak}");
            eprintln!("JACOB_FIRSTMIC_{phase}_CH{lane}_ABOVE100={above}");
        }
    }
}
struct OnCaptureExit<F: FnOnce()>(Option<F>);""")
    s=once(s,
"""    let mut active=false;
    let mut total=0;""",
"""    let mut active=false;
    let mut total=0;
    let mut prewake=FirstMicPhase::default();
    let mut post_0_1s=FirstMicPhase::default();
    let mut post_after1s=FirstMicPhase::default();
    let mut post_events:u64=0;""")
    s=once(s,
"""                match ev{
                    FrontendEvent::Wake{preroll,..}=>{""",
"""                match ev{
                    FrontendEvent::Levels{channel_mean,channel_peak,vqe_mean,vqe_peak,..}=>{
                        if !active{prewake.push(channel_mean,channel_peak,vqe_mean,vqe_peak);}
                        else{
                            if post_events<32{post_0_1s.push(channel_mean,channel_peak,vqe_mean,vqe_peak);}
                            else{post_after1s.push(channel_mean,channel_peak,vqe_mean,vqe_peak);}
                            post_events+=1;
                        }
                    }
                    FrontendEvent::Wake{preroll,..}=>{""")
    s=once(s,
"""    drop(disable);
    if h.stats().dropped_frames!=0{return Err("capture dropped frames");}""",
"""    // Print after first capture stops but before dropping its owned handle.
    // These are numeric summaries only; original PCM, stop receipt and Go
    // input semantics remain untouched.
    prewake.report("PREWAKE");
    post_0_1s.report("POST0_1S");
    post_after1s.report("POSTAFTER1S");
    drop(disable);
    if h.stats().dropped_frames!=0{return Err("capture dropped frames");}""")
    s=once(s,
"""mod tests{
    use super::*;""",
"""mod tests{
    use super::*;
    #[test] fn firstmic_numeric_counters_ignore_speech_content(){
        let mut d=FirstMicPhase::default();
        d.push([0,5,100,200,25,2],[0,9,180,210,60,8],8,20);
        d.push([4,100,99,1,0,0],[6,140,110,5,0,0],4,25);
        assert_eq!(d.events,2);
        assert_eq!(d.mean_sums,[4,105,199,201,25,2]);
        assert_eq!(d.peaks,[6,140,180,210,60,8]);
        assert_eq!(d.above100,[0,1,1,1,0,0]);
        assert_eq!(d.vqe_sum,12);
        assert_eq!(d.vqe_peak,25);
    }
    #[test] fn firstmic_numeric_zero_events_are_safe_to_report(){
        let d=FirstMicPhase::default();
        assert_eq!(d.events,0);
        assert_eq!(d.peaks,[0;6]);
        d.report("EMPTY");
    }""")
    return s

def main(args):
    if len(args)!=3:
        raise SystemExit("usage: firstturn_levels_overlay.py MATERIALIZED_FRONTEND.RS MATERIALIZED_FIRSTTURN.RS")
    front,src=map(pathlib.Path,args[1:])
    if not front.is_file() or not src.is_file() or front.is_symlink() or src.is_symlink():
        raise SystemExit("FIRSTMIC_REFUSED_NONREGULAR_SOURCE")
    if git_blob(front)!=UPSTREAM_FRONTEND_BLOB or git_blob(src)!=FIRST_SOURCE_BLOB:
        raise SystemExit("FIRSTMIC_REFUSED_UNRECOGNIZED_PINNED_SOURCE")
    a,b=front.read_text(),src.read_text()
    x,y=frontend_patch(a),source_patch(b)
    for immutable in (
        'h.set_streaming(true)',"h.wake_handled()",
        'SOURCE_RECEIPT: &[u8] = b"JACOB_SOURCE_RELEASED_V1\\n";',
        'if !unmuted()',
        "match tx.try_send(bytes(chunk))",
        'ExitCode::from(1)'
    ):
        if x.count(immutable)!=a.count(immutable) and immutable in a:
            raise AssertionError("frontend semantic change: "+immutable)
        if y.count(immutable)!=b.count(immutable) and immutable in b:
            raise AssertionError("capture semantic change: "+immutable)
    if 'shared.stream.load(Relaxed)' in x[x.index('let omni = eng.output(VQE_OMNI);'):x.index('if let Some(d) = omni',x.index('let omni = eng.output(VQE_OMNI);'))]:
        raise AssertionError("pre-wake mic events are still streaming-gated")
    front.write_text(x)
    src.write_text(y)
    print("FIRSTMIC_PINNED_UPSTREAM_AND_BASELINE_CAPTURE_VERIFIED=yes")
    print("FIRSTMIC_6_LANES_BEFORE_AND_AFTER_WAKE_NUMERIC_ONLY=yes")
    print("FIRSTMIC_SOURCE_WAKE_MUTE_ACK_UNMODIFIED=yes")
    print("FIRSTMIC_NO_DEVICE_WRITE=yes")
if __name__=="__main__":
    main(sys.argv)
