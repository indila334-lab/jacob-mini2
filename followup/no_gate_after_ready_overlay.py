#!/usr/bin/env python3
"""R4diag isolated 2nd-turn patch: remove ONLY local amplitude activation gate.

This patch is applied AFTER the existing upstream-SHA-pinned rawdiag and
six-lane ALSA numeric diagnostic overlays. It does NOT patch first capture,
physical mic mute, Go, first playback, XiaoZhi mode, guardian or stock Alice.
After 16 calibration chunks, output a bounded wake-free PCM stream from first
post-READY audio regardless of amplitude. Go's existing 7.2s manual-input
fallback and the source's stop/ACK/22s deadline are unchanged. Continuous
forwarding includes quiet background audio; explicit --live only.
"""
import pathlib
import sys

READY='''                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                    }
'''
READY_NEW='''                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                        // Do not forward pre-READY warmup noise.
                        preroll.clear();
                    }
'''
LISTEN='''                                GateEvent::Listening=>listening_events+=1,
'''
LISTEN_NEW='''                                GateEvent::Listening=>{
                                    listening_events+=1;
                                    // First real post-READY frame opens the
                                    // second turn WITHOUT an amplitude gate.
                                    // Existing first-turn, 16-frame READY,
                                    // manual Go stop, GPIO mute and ACK stay.
                                    active=true;
                                    end=Instant::now()+Duration::from_secs(22);
                                    eprintln!("JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE");
                                    for samples in preroll.drain(..){
                                        submit(&tx,&mut total,&samples)?;
                                    }
                                },
'''
GUARDS=(
    'JACOB_FOLLOWUP_ARMED',
    'JACOB_FOLLOWUP_LISTENING_READY',
    'JACOB_FOLLOWUP_ALSA_CH{lane}_LISTEN_MEAN',
    'JACOB_FOLLOWUP_RAW_LISTEN_MEAN',
    'if !unmuted(){return Err("mic muted or unknown");}',
    'if !unmuted(){return Err("mic muted");}',
    'if !unmuted(){return Err("mic muted before end");}',
    'if !allowed(){return Err("mic muted during output");}',
    'write_chunk(&mut ack,SOURCE_RECEIPT,unmuted,Duration::from_secs(2))',
    'Duration::from_secs(30)',
    'Duration::from_secs(60)',
    'Duration::from_secs(45)',
    'GateEvent::SpeechStarted=>{',
    'JACOB_FOLLOWUP_WAKE_RECOVERY',
)

def patch(s):
    if s.count(READY)!=1 or s.count(LISTEN)!=1:
        raise ValueError("unexpected materialized followup or already patched")
    for marker in GUARDS:
        if s.count(marker)!=1:
            raise ValueError("required gate/guardian/source anchor absent or ambiguous: "+marker)
    out=s.replace(READY,READY_NEW,1).replace(LISTEN,LISTEN_NEW,1)
    if out.replace(READY_NEW,READY,1).replace(LISTEN_NEW,LISTEN,1)!=s:
        raise AssertionError("unrelated followup source changed")
    for marker in GUARDS:
        if out.count(marker)!=s.count(marker):
            raise AssertionError("modified unrelated safety/lifecycle code: "+marker)
    if out.count('JACOB_FOLLOWUP_NO_LOCAL_VOLUME_GATE')!=1:
        raise AssertionError("new route not uniquely active")
    return out

def main(args):
    if len(args)!=2:
        raise SystemExit("usage: no_gate_after_ready_overlay.py MATERIALIZED_6LANE_FOLLOWUP.RS")
    p=pathlib.Path(args[1])
    if not p.is_file() or p.is_symlink():
        raise SystemExit("R4_NOGATE_REFUSE_INVALID_PATH")
    original=p.read_text()
    p.write_text(patch(original))
    print("R4_NOGATE_ONLY_POSTREADY_PCM_ACTIVATION=yes")
    print("R4_NOGATE_GPIO_MUTE_SOURCE_ACK_STOCK_UNCHANGED=yes")
    print("R4_NOGATE_FIRST_GO_AND_STOCK_UNTOUCHED=yes")
if __name__=="__main__":
    main(sys.argv)
