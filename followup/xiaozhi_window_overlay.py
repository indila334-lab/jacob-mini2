#!/usr/bin/env python3
"""BUILD-ONLY experiment: activate bounded follow-up after real VQE readiness.

The installed R4diag and baseline Rust remain unchanged. The EXISTING Go
two-turn supervisor keeps one XiaoZhi session; its manual input sender already
has a 7.2-second no-speech fallback and local mic GPIO guards. This opt-in
source does not rely on amplitude for starting the follow-up PCM stream.
It does NOT promise silent-cloud behaviour: foreground/background audio may
reach XiaoZhi. Not suitable for use before separate privacy and end-to-end tests.
"""
from pathlib import Path
import subprocess
import sys

PIN="0725a247926eadbdba7d9253553fef09ef7fcd92"
OLD_READY='''                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                    }
'''
NEW_READY='''                        eprintln!("JACOB_FOLLOWUP_LISTENING_READY");
                        // Discard warmup/startup noise from the cloud stream.
                        preroll.clear();
                    }
'''
OLD_LISTEN='''                                GateEvent::Listening=>listening_events+=1,
'''
NEW_LISTEN='''                                GateEvent::Listening=>{
                                    listening_events+=1;
                                    // XiaoZhi-style continuous window: the REAL first
                                    // post-calibration Audio opens input with no
                                    // independent speech-amplitude prerequisite.
                                    // Go preserves one session, uses manual listen
                                    // and ends its no-speech input after 7.2 s.
                                    // The existing source stop ACK / mute / total
                                    // deadline / restoration chain is untouched.
                                    active=true;
                                    end=Instant::now()+Duration::from_secs(22);
                                    eprintln!("JACOB_FOLLOWUP_OPEN_WINDOW_NO_LOCAL_GATE");
                                    for samples in preroll.drain(..) {
                                        submit(&tx,&mut total,&samples)?;
                                    }
                                },
'''
def patch(source: str) -> str:
    if source.count(OLD_READY)!=1 or source.count(OLD_LISTEN)!=1:
        raise ValueError("unrecognized or already patched capture")
    changed=source.replace(OLD_READY,NEW_READY,1).replace(OLD_LISTEN,NEW_LISTEN,1)
    if changed.replace(NEW_READY,OLD_READY,1).replace(NEW_LISTEN,OLD_LISTEN,1)!=source:
        raise AssertionError("unrelated source changed")
    for guard in (
        'if !unmuted(){return Err("mic muted or unknown");}',
        'if !unmuted(){return Err("mic muted");}',
        'if !unmuted(){return Err("mic muted before end");}',
        'write_chunk(&mut ack,SOURCE_RECEIPT,unmuted,Duration::from_secs(2))',
        'if !allowed(){return Err("mic muted during output");}',
        'JACOB_FOLLOWUP_LISTENING_READY',
        'JACOB_FOLLOWUP_ARMED',
        'Duration::from_secs(60)',
        'Duration::from_secs(45)',
    ):
        if guard not in changed:
            raise AssertionError("safety guard lost: "+guard)
    return changed

def main(args):
    if len(args)!=2:
        raise SystemExit("usage: xiaozhi_window_overlay.py MATERIALIZED_CAPTURE.RS")
    path=Path(args[1])
    if not path.is_file() or path.is_symlink():
        raise SystemExit("must be an existing regular materialized source file")
    sha=subprocess.check_output(["git","hash-object",str(path)],text=True).strip()
    if sha!=PIN:
        raise SystemExit("R4_XIAOZHI_WINDOW_REFUSED_UNRECOGNIZED_CAPTURE_SHA")
    source=path.read_text()
    out=patch(source)
    path.write_text(out)
    print("R4_XIAOZHI_WINDOW_SOURCE_PIN=verified")
    print("R4_XIAOZHI_WINDOW_SOURCE_ONLY_CONTINUOUS_AFTER_READY=yes")
    print("R4_XIAOZHI_WINDOW_ON_DEVICE=no")

if __name__=="__main__":
    main(sys.argv)
