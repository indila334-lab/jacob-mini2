// SPDX-License-Identifier: AGPL-3.0-only
// Mini 2 local invitation and fallback, December 2026. No speech, audio files or network.
use pulsar_alsa::{Format, HwRequest};
use pulsar_core::model::Model;
use std::f64::consts::PI;
use std::time::{Duration, Instant};

const RATE: usize = 48000;

fn bell(t: f64, duration: f64, hz: f64, level: f64) -> f64 {
    if t <= 0. || t >= duration {
        return 0.;
    }
    let phase = 2. * PI * hz * t;
    let taper = |x: f64| 0.5 - 0.5 * (PI * x.min(1.)).cos();
    level
        * (-16. * t).exp()
        * taper(t / 0.009)
        * taper((duration - t) / 0.024)
        * (phase.sin() + 0.16 * (2.008 * phase).sin() + 0.04 * (3.005 * phase).sin())
}

fn invitation(first: bool) -> Vec<i16> {
    let count = RATE / 1000 * if first { 265 } else { 158 };
    let mut pcm = Vec::with_capacity(count * 2);
    for j in 0..count {
        let t = j as f64 / RATE as f64;
        let x = if first {
            bell(t, 0.145, 523.2511, 1820.) + bell(t - 0.098, 0.16, 783.9909, 2020.)
        } else {
            bell(t, 0.15, 783.9909, 1850.)
        };
        let sample = x.round() as i16;
        pcm.extend_from_slice(&[sample, sample]);
    }
    pcm
}

// No caller-supplied audio is accepted. The only possible output while the
// input device is open is the fixed two-note motif or its shorter last note.
// Source voice epochs remain disabled until this function has returned.
pub fn play(m: &Model, first: bool) -> Result<(), i32> {
    if !super::unmuted() {
        return Err(-libc::ECANCELED);
    }
    let frames = invitation(first);
    let mut p = pulsar_alsa::open_playback_nonblock(m)?;
    let hw = p.set_hw_params(&HwRequest {
        format: Format::S16Le,
        channels: 2,
        rate: RATE as u32,
        rate_exact: true,
        period_frames: Some(480),
        buffer_frames: Some(3840),
    })?;
    if hw.rate != RATE as u32 {
        return Err(-libc::EINVAL);
    }
    p.set_sw_params(hw.period_frames.clamp(1, 960), hw.period_frames.max(1))?;
    p.prepare()?;
    let end = Instant::now() + Duration::from_secs(2);
    let mut offset = 0;
    let cancelled = || !super::unmuted() || Instant::now() >= end;
    while offset < frames.len() / 2 {
        if cancelled() {
            let _ = p.drop_frames();
            return Err(-libc::ECANCELED);
        }
        let available = frames.len() / 2 - offset;
        match p.writei_s16(&frames[2 * offset..], available.min(960)) {
            Ok(0) => {
                p.wait(10)?;
            }
            Ok(n) if n <= available => offset += n,
            Ok(_) => return Err(-libc::EIO),
            Err(e) if e == -libc::EAGAIN => {
                p.wait(10)?;
            }
            Err(e) => return Err(e),
        }
    }
    loop {
        if cancelled() {
            let _ = p.drop_frames();
            return Err(-libc::ECANCELED);
        }
        match p.drain_local() {
            Ok(()) => return Ok(()),
            Err(e) if e == -libc::EAGAIN => std::thread::sleep(Duration::from_millis(2)),
            Err(e) => return Err(e),
        }
    }
}

// Use only the green channels known to this model. Do not select a trigger,
// change the hardware mute indication, touch the clock, or create sysfs files.
pub struct ReadyLight(Vec<(String, String)>);
impl ReadyLight {
    pub fn show() -> Option<Self> {
        use pulsar_core::sysfs::{read_file, write_file};
        let mut saved = Vec::new();
        for n in 1..=6 {
            let root = format!("/sys/class/leds/mini2:green:ring{n}");
            if read_file(&format!("{root}/trigger")).is_some_and(|s| !s.contains("[none]")) {
                continue;
            }
            let path = format!("{root}/brightness");
            let Some(old) = read_file(&path) else {
                continue;
            };
            let Some(max) = read_file(&format!("{root}/max_brightness"))
                .and_then(|v| v.trim().parse::<u32>().ok())
            else {
                continue;
            };
            if max == 0 || old.trim().parse::<u32>().is_err() {
                continue;
            }
            if write_file(&path, &format!("{}\n", (max / 3).max(1))) {
                saved.push((path, old));
            }
        }
        if saved.is_empty() {
            None
        } else {
            Some(Self(saved))
        }
    }
}

impl Drop for ReadyLight {
    fn drop(&mut self) {
        for (p, value) in &self.0 {
            pulsar_core::sysfs::write_file(p, value);
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn bounded_fixed_notes() {
        for (first, ms, peak) in [(true, 265, 2163), (false, 158, 1712)] {
            let v = super::invitation(first);
            assert_eq!(v.len(), ms * 96);
            assert_eq!((v[0], v[v.len() - 1]), (0, 0));
            assert_eq!(v.iter().map(|x| x.abs()).max(), Some(peak));
            assert!(v.chunks_exact(2).all(|c| c[0] == c[1]));
        }
    }
}
