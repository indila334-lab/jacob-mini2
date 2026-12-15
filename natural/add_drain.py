"""Add the optional ALSA drain call to the verified temporary Pulsar source only."""
import sys
from pathlib import Path


def before(path, anchor, addition):
    s = path.read_text()
    if s.count(anchor) != 1:
        raise ValueError(f"unrecognised Pulsar source {path.name}")
    path.write_text(s.replace(anchor, addition + anchor))


root = Path(sys.argv[1]) / 'crates/pulsar-alsa/src'
before(root/'ffi.rs', '    pcm_drop: unsafe', '''    // Jacob, 2026-12-15. Only for the locally generated invitation.
    pcm_drain: Option<unsafe extern "C" fn(*mut Pcm) -> c_int>,
''')
before(root/'ffi.rs', '            pcm_drop: sym', '''            pcm_drain: sym(&lib, c"snd_pcm_drain").ok(),
''')
before(root/'ffi.rs', '    pub(crate) fn drop_frames(&mut self)', '''    pub(crate) fn drain_local(&mut self) -> i32 {
        match self.lib.pcm_drain {
            // SAFETY: this live handle is exclusively borrowed. The ABI is
            // int snd_pcm_drain(snd_pcm_t *pcm), like snd_pcm_drop.
            Some(f) => unsafe { f(self.pcm.as_ptr()) },
            None => -libc::ENOSYS,
        }
    }

    /// snd_pcm_drop.
''')
before(root/'lib.rs', '    /// snd_pcm_drop.', '''    /// Jacob 2026-12-15. Require a completed local chime before voice input.
    pub fn drain_local(&mut self) -> Result<(), i32> {
        ok(self.raw.drain_local())
    }

''')

# Post-cue wake-up. In the disabled epoch only, revisit the epoch every
# 2 ms rather than waiting up to 200 ms for another ALSA period. Preserve
# the real drop/prepare and FIFO epoch change required for privacy.
frontend = Path(sys.argv[1]) / 'crates/pulsar-audio/src/frontend.rs'
s = frontend.read_text()
old = 'match p.wait(READ_WAIT_MS) {'
if s.count(old) != 1:
    raise ValueError('capture polling has changed')
frontend.write_text(s.replace(old, '''// Jacob 2026-12-15. React to end of local chime promptly.
            match p.wait(if epoch.enabled() { READ_WAIT_MS } else { 2 }) {'''))
