// SPDX-License-Identifier: AGPL-3.0-only
// Separate bounded FOLLOW-UP source: no wake word, no network, no file recordings.
// This does not start any system service and cannot run while stock ALSA owns capture.
// S16LE 16 kHz mono on stdout; bounded queue absorbs connection setup latency.
#![deny(unsafe_code)]
use std::{fs, io, os::fd::AsFd, path::PathBuf, process::ExitCode, time::Duration};
use std::collections::VecDeque;
#[path = "jacob_followup_capture/followup_gate.rs"] mod followup_gate;
use followup_gate::{FollowupGate,GateEvent};
use std::os::unix::fs::FileTypeExt;
use tokio::{io::{AsyncReadExt, AsyncWrite, AsyncWriteExt}, net::unix::pipe, sync::{watch, mpsc::{channel, Sender, Receiver, error::TrySendError}}};
use pulsar_audio::FrontendEvent;
use tokio::time::{Instant, MissedTickBehavior};
const GPIO: &str = "/sys/class/gpio/gpio414/value";
const WAKE: &str = "/system/vendor/quasar/spotter_models/activation/alisa";
const MAX: usize = 16000 * 20;
const QUEUE: usize = 256; // <= 8.2 s of normal 512-sample chunks
fn unmuted() -> bool { fs::read_to_string(GPIO).is_ok_and(|s| s.trim()=="1") }
fn bytes(samples:&[i16])->Vec<u8>{samples.iter().flat_map(|x|x.to_le_bytes()).collect()}
fn submit(tx:&Sender<Vec<u8>>, total:&mut usize, samples:&[i16])->Result<(), &'static str>{
    let n=samples.len().min(MAX.saturating_sub(*total));
    for chunk in samples[..n].chunks(512){
        match tx.try_send(bytes(chunk)){
            Ok(())=>*total+=chunk.len(),
            Err(TrySendError::Full(_))=>return Err("stream queue full"),
            Err(TrySendError::Closed(_))=>return Err("stream reader closed"),
        }
    }
    Ok(())
}
// The capture future can be dropped by try_join on a writer error or by
// the outer timeout. Request frontend disable on every exit, not only MAX.
// This guard is not a hardware-stop acknowledgement.
struct OnCaptureExit<F: FnOnce()>(Option<F>);
impl<F: FnOnce()> Drop for OnCaptureExit<F> {
    fn drop(&mut self) {
        if let Some(disable)=self.0.take(){disable();}
    }
}
// A cooperative stop is only a request to finish this explicitly activated
// local source. It cannot activate capture or modify a system service.
async fn wait_stop(stop: &mut Option<watch::Receiver<bool>>)->Result<(), &'static str>{
    match stop {
        None=>std::future::pending::<Result<(), &'static str>>().await,
        Some(rx)=>{
            loop{
                if *rx.borrow_and_update(){return Ok(());}
                rx.changed().await.map_err(|_|"stop channel closed")?;
            }
        }
    }
}
async fn capture(tx:Sender<Vec<u8>>,mut stop:Option<watch::Receiver<bool>>)->Result<usize,&'static str>{
    if !unmuted(){return Err("mic muted or unknown");}
    let m=pulsar_core::model::detect_model().ok_or("unknown model")?;
    if m.codename!="station-mini2"{return Err("wrong model");}
    pulsar_alsa::init(m);
    let (h,mut rx)=pulsar_audio::spawn(m,vec![PathBuf::from(WAKE)],None,true);
    let disable=OnCaptureExit(Some(||{
        h.set_streaming(false);
        h.set_detection(false);
    }));
    if h.frame()!=512||h.initial_wake_model().as_os_str().is_empty(){return Err("frontend unavailable");}
    // Start VQE streaming only after playback has fully drained.
    // IMPORTANT: Pulsar's set_detection(false) disables *all* voice input,
    // including Audio; wake-free means we simply do not REQUIRE a Wake event.
    let stream_start = Instant::now();
    h.set_streaming(true);
    let mut end=Instant::now()+Duration::from_secs(30);
    let mut active=false;
    let mut total=0;
    let mut gate=FollowupGate::new();
    // Count-only hardware diagnostics: never write PCM, transcript or token.
    let mut audio_events:u64=0;
    let mut discarded_events:u64=0;
    let mut wake_events:u64=0;
    let mut calibrated_events:u64=0;
    let mut listening_events:u64=0;
    let mut preroll:VecDeque<Vec<i16>>=VecDeque::with_capacity(12);
    let mut tick=tokio::time::interval(Duration::from_millis(50));
    tick.set_missed_tick_behavior(MissedTickBehavior::Delay);
    eprintln!("JACOB_FOLLOWUP_ARMED");
    loop{
        if !unmuted(){return Err("mic muted or unknown");}
        if Instant::now()>=end{
            if !active {
                eprintln!("JACOB_FOLLOWUP_DIAG_AUDIO_EVENTS={audio_events}");
                eprintln!("JACOB_FOLLOWUP_DIAG_DISCARDED_EVENTS={discarded_events}");
                eprintln!("JACOB_FOLLOWUP_DIAG_WAKE_EVENTS={wake_events}");
                eprintln!("JACOB_FOLLOWUP_DIAG_CALIBRATION_EVENTS={calibrated_events}");
                eprintln!("JACOB_FOLLOWUP_DIAG_LISTENING_EVENTS={listening_events}");
                let d = gate.diagnostic_levels();
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MIN={}", d[0]);
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MAX={}", d[1]);
                eprintln!("JACOB_FOLLOWUP_GATE_CAL_MEAN={}", d[2]);
                eprintln!("JACOB_FOLLOWUP_GATE_LISTEN_MEAN={}", d[3]);
                eprintln!("JACOB_FOLLOWUP_GATE_LISTEN_PEAK={}", d[4]);
                eprintln!("JACOB_FOLLOWUP_GATE_ABOVE_THRESHOLD={}", d[5]);
                eprintln!("JACOB_FOLLOWUP_GATE_LONGEST_STREAK={}", d[6]);
            }
            return Err(if active{"stream deadline"}else{"followup idle"});
        }
        tokio::select!{
            biased;
            request=wait_stop(&mut stop)=>{
                request?;
                if !active||total==0{return Err("stop before activation");}
                break;
            }
            _=tick.tick()=>{},
            ev=rx.recv()=>{
                let ev=ev.ok_or("frontend closed")?;
                if h.discard_stale_voice(&ev){discarded_events+=1;continue;}
                if !unmuted(){return Err("mic muted");}
                match ev{
                    FrontendEvent::Audio{pcm,..}=>{
                        audio_events+=1;
                        if !active{
                            if preroll.len()==12{preroll.pop_front();}
                            preroll.push_back(pcm.clone());
                            match gate.push(&pcm) {
                                GateEvent::Calibrating=>{
                    calibrated_events+=1;
                    // READY follows the sixteenth received PCM calibration frame.
                    if calibrated_events == 16 {
                        eprintln!("JACOB_FOLLOWUP_READY_AFTER_MS={}", stream_start.elapsed().as_millis());
                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                    }
                },
                                GateEvent::Listening=>listening_events+=1,
                                GateEvent::SpeechStarted=>{
                                    active=true;
                                    end=Instant::now()+Duration::from_secs(22);
                                    eprintln!("JACOB_FOLLOWUP_SPEECH_STARTED");
                                    for samples in preroll.drain(..){submit(&tx,&mut total,&samples)?;}
                                }
                                GateEvent::Active=>{},
                            }
                        }else{
                            submit(&tx,&mut total,&pcm)?;
                        }
                        if total==MAX{break;}
                    }
                    FrontendEvent::Wake{preroll:wake_pcm,..}=>{
                        wake_events+=1;
                        h.wake_handled();
                        // The normal follow-up path remains wake-free. However, if the
                        // calibrated gate missed actual speech and the highly selective
                        // hardware spotter detected "алиса", do not discard that utterance.
                        // This also accepts a follow-up WITH a wake word as a recovery path.
                        if !active {
                            active=true;
                            end=Instant::now()+Duration::from_secs(22);
                            eprintln!("JACOB_FOLLOWUP_WAKE_RECOVERY");
                            if preroll.is_empty() {
                                if !wake_pcm.is_empty(){submit(&tx,&mut total,&wake_pcm)?;}
                            } else {
                                for samples in preroll.drain(..){submit(&tx,&mut total,&samples)?;}
                            }
                        }
                    },
                    _=>{}
                }
            }
        }
    }
    drop(disable);
    if h.stats().dropped_frames!=0{return Err("capture dropped frames");}
    if !unmuted(){return Err("mic muted before end");}
    // Last locally held handle drops here; upstream joins frontend threads.
    // Its drop does not independently report ALSA close success.
    drop(h);
    Ok(total)
}
// A cancellable asynchronous writer. A stalled downstream reader must not
// leave a capture thread blocked forever. Each write is cancellation-safe;
// never retry bytes already accepted by the pipe.
async fn write_chunk<W: AsyncWrite+Unpin>(
    out:&mut W, chunk:&[u8], allowed:impl Fn()->bool, limit:Duration,
)->Result<(), &'static str>{
    let deadline=Instant::now()+limit;
    let mut offset=0;
    while offset<chunk.len(){
        if !allowed(){return Err("mic muted during output");}
        let remaining=deadline.saturating_duration_since(Instant::now());
        if remaining.is_zero(){return Err("stream output stalled");}
        match tokio::time::timeout(remaining.min(Duration::from_millis(50)),out.write(&chunk[offset..])).await{
            Ok(Ok(0))=>return Err("stream write zero"),
            Ok(Ok(n))=>offset+=n,
            Ok(Err(_))=>return Err("stream reader closed"),
            Err(_)=>continue,
        }
    }
    Ok(())
}
async fn write_pcm(mut rx:Receiver<Vec<u8>>,mut out:pipe::Sender)->Result<(), &'static str>{
    while let Some(chunk)=rx.recv().await{
        write_chunk(&mut out,&chunk,unmuted,Duration::from_secs(8)).await?;
    }
    Ok(())
}
async fn run()->Result<usize,&'static str>{
    // Only pipe output is supported. Duplicate the descriptor safely and
    // register it with Tokio; no blocking stdout thread or unbounded join.
    let fd=io::stdout().as_fd().try_clone_to_owned().map_err(|_|"stdout descriptor")?;
    let out=pipe::Sender::from_owned_fd(fd).map_err(|_|"stdout must be a pipe")?;
    let (tx,rx)=channel::<Vec<u8>>(QUEUE);
    // An error in either future drops its peer. Normal completion drains
    // bounded queued PCM; an outer local deadline also bounds drain time.
    match tokio::time::timeout(Duration::from_secs(45),async{
        tokio::try_join!(capture(tx,None),write_pcm(rx,out))
    }).await{
        Ok(Ok((total,())))=>Ok(total),
        Ok(Err(e))=>Err(e),
        Err(_)=>Err("capture or output deadline"),
    }
}
// The caller supplies three already authorized pipes: stdin = stop byte,
// stdout = PCM, fd 3 = receipt. No new device permissions or process control.
const SOURCE_RECEIPT: &[u8] = b"JACOB_SOURCE_RELEASED_V1\n";
async fn receive_stop(mut input:pipe::Receiver, tx:watch::Sender<bool>)->Result<(), &'static str>{
    let mut command=[0u8;1];
    input.read_exact(&mut command).await.map_err(|_|"stop pipe closed")?;
    if command!=[b'S']{return Err("invalid stop command");}
    tx.send_replace(true);
    Ok(())
}
async fn write_until_stop(rx:Receiver<Vec<u8>>,out:pipe::Sender,mut stop:Option<watch::Receiver<bool>>)->Result<(), &'static str>{
    tokio::select!{
        biased;
        result=write_pcm(rx,out)=>result,
        request=wait_stop(&mut stop)=>request,
    }
}
async fn run_ack()->Result<usize,&'static str>{
    // Check all pipe types before entering capture. A missing control or
    // acknowledgement channel is an error, never a fallback to live input.
    for path in ["/proc/self/fd/0","/proc/self/fd/1","/proc/self/fd/3"]{
        if !fs::metadata(path).map_err(|_|"missing handshake pipe")?.file_type().is_fifo(){return Err("handshake requires pipes");}
    }
    let input=pipe::Receiver::from_owned_fd(io::stdin().as_fd().try_clone_to_owned().map_err(|_|"stop descriptor")?).map_err(|_|"stop pipe")?;
    let out=pipe::Sender::from_owned_fd(io::stdout().as_fd().try_clone_to_owned().map_err(|_|"PCM descriptor")?).map_err(|_|"PCM pipe")?;
    let ack=fs::OpenOptions::new().write(true).open("/proc/self/fd/3").map_err(|_|"receipt descriptor")?;
    let mut ack=pipe::Sender::from_owned_fd(ack.into()).map_err(|_|"receipt pipe")?;
    let (control,stop)=watch::channel(false);
    let (tx,rx)=channel::<Vec<u8>>(QUEUE);
    // Even natural completion must receive the explicit stop request.
    // On any error both peers are cancelled and no receipt is emitted.
    let total=match tokio::time::timeout(Duration::from_secs(60),async{
        let ((total,()),())=tokio::try_join!(
            async{tokio::try_join!(capture(tx,Some(stop.clone())),write_until_stop(rx,out,Some(stop)))},
            receive_stop(input,control)
        )?;
        Ok::<usize,&'static str>(total)
    }).await{
        Ok(result)=>result?,
        Err(_)=>return Err("capture or handshake deadline"),
    };
    if !unmuted(){return Err("mic muted before receipt");}
    // Both local futures are finished, the capture handle has dropped,
    // and no queued PCM can be written after this receipt.
    write_chunk(&mut ack,SOURCE_RECEIPT,unmuted,Duration::from_secs(2)).await?;
    Ok(total)
}
fn main()->ExitCode{
    let args=std::env::args().skip(1).collect::<Vec<_>>();
    let acknowledged=args==["--stream-followup-ack"];
    if !acknowledged{return ExitCode::from(2);}
    pulsar_core::init_logger();pulsar_core::add_own_target(module_path!());
    let rt=match tokio::runtime::Builder::new_current_thread().enable_io().enable_time().build(){Ok(r)=>r,Err(_)=>return ExitCode::from(1)};
    let result=if acknowledged{rt.block_on(run_ack())}else{rt.block_on(run())};
    match result{
        Ok(total)=>{eprintln!("JACOB_STREAM_SAMPLES={total}");ExitCode::SUCCESS}
        Err("followup idle")=>{eprintln!("JACOB_FOLLOWUP_IDLE");ExitCode::from(3)}
        Err(e)=>{eprintln!("JACOB_FOLLOWUP_ERROR={e}");ExitCode::from(1)}
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test] fn cleanup_runs_once_on_success_and_error(){
        use std::cell::Cell;
        let calls=Cell::new(0);
        {
            let guard=OnCaptureExit(Some(||calls.set(calls.get()+1)));
            drop(guard);
        }
        assert_eq!(calls.get(),1);
        let early=||->Result<(),&'static str>{
            let _guard=OnCaptureExit(Some(||calls.set(calls.get()+1)));
            Err("synthetic capture failure")
        };
        assert_eq!(early(),Err("synthetic capture failure"));
        assert_eq!(calls.get(),2);
    }
    #[tokio::test(flavor="current_thread")]
    async fn cleanup_runs_when_pending_future_is_dropped(){
        use std::cell::Cell;
        let calls=Cell::new(0);
        {
            let task=async{
                let _guard=OnCaptureExit(Some(||calls.set(calls.get()+1)));
                std::future::pending::<()>().await;
            };
            assert!(tokio::time::timeout(Duration::from_millis(20),task).await.is_err());
        }
        assert_eq!(calls.get(),1);
    }
    #[tokio::test(flavor="current_thread")]
    async fn handshake_accepts_only_explicit_stop(){
        for (command,valid) in [(Some(b'S'),true),(Some(b'X'),false),(None,false)]{
            let(mut writer,reader)=pipe::pipe().unwrap();
            let(signal,mut stop)=watch::channel(false);
            if let Some(byte)=command{writer.write_all(&[byte]).await.unwrap();}
            drop(writer);
            assert_eq!(receive_stop(reader,signal).await.is_ok(),valid);
            assert_eq!(*stop.borrow_and_update(),valid);
        }
    }
    #[tokio::test(flavor="current_thread")]
    async fn handshake_stops_idle_writer_without_hardware(){
        let(_tx,rx)=channel(1);
        let(out,_reader)=pipe::pipe().unwrap();
        let(signal,stop)=watch::channel(false);
        signal.send_replace(true);
        assert!(tokio::time::timeout(Duration::from_millis(100),write_until_stop(rx,out,Some(stop))).await.unwrap().is_ok());
    }
    #[test] fn exact_order(){
        let(tx,mut rx)=channel(2);let mut n=0;
        submit(&tx,&mut n,&[1,-2,32767]).unwrap();
        assert_eq!(n,3);assert_eq!(rx.try_recv().unwrap(),[1,0,254,255,255,127]);
    }
    #[test] fn bound_and_backpressure(){
        let(tx,mut rx)=channel(1);let mut n=MAX-2;
        submit(&tx,&mut n,&[1,2,3]).unwrap();assert_eq!(n,MAX);
        assert_eq!(rx.try_recv().unwrap(),[1,0,2,0]);
        let mut m=0;submit(&tx,&mut m,&[0;512]).unwrap();
        assert_eq!(submit(&tx,&mut m,&[1]),Err("stream queue full"));assert_eq!(m,512);
    }
    #[tokio::test(flavor="current_thread")]
    async fn async_output_preserves_bytes(){
        use tokio::io::AsyncReadExt;
        let (mut out,mut input)=pipe::pipe().unwrap();
        write_chunk(&mut out,&[1,0,254,255],||true,Duration::from_millis(100)).await.unwrap();
        let mut got=[0;4];
        input.read_exact(&mut got).await.unwrap();
        assert_eq!(got,[1,0,254,255]);
    }
    #[tokio::test(flavor="current_thread")]
    async fn unread_pipe_has_bounded_wait(){
        let (mut out,_input)=pipe::pipe().unwrap();
        // Keep the reader alive but deliberately do not read. Fill the kernel
        // buffer with synthetic bytes so the next write cannot progress.
        let bytes=[0u8;4096];
        loop{
            if tokio::time::timeout(Duration::from_millis(20),out.write(&bytes)).await.is_err(){break;}
        }
        let start=Instant::now();
        assert_eq!(write_chunk(&mut out,&[1;1024],||true,Duration::from_millis(60)).await,Err("stream output stalled"));
        assert!(start.elapsed()<Duration::from_secs(1));
    }
    #[tokio::test(flavor="current_thread")]
    async fn muted_output_refuses_data(){
        let (mut out,_input)=pipe::pipe().unwrap();
        assert_eq!(write_chunk(&mut out,&[1;1024],||false,Duration::from_millis(100)).await,Err("mic muted during output"));
    }
}
