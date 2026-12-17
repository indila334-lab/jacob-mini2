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
            // +9.54 dB for the initial two notes only, before PCM rounding.
            3. * (bell(t, 0.145, 523.2511, 1820.) + bell(t - 0.098, 0.16, 783.9909, 2020.))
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
pub struct ReadyLight(Vec<(String, String, String)>);
impl ReadyLight {
    pub fn show() -> Option<Self> {
        Self::at("/sys/class/leds", super::unmuted)
    }

    fn at(dir: &str, allowed: impl Fn() -> bool) -> Option<Self> {
        use pulsar_core::sysfs::{read_file, write_file};
        let mut saved = Vec::new();
        for n in 1..=6 {
            if !allowed() {
                break;
            }
            let root = format!("{dir}/mini2:green:ring{n}");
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
            let level = (max / 3).max(1).to_string();
            if level != old.trim() && write_file(&path, &format!("{level}\n")) {
                if read_file(&path).is_some_and(|v| v.trim() == level) {
                    saved.push((path, old, level));
                } else {
                    write_file(&path, &old);
                }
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
        use pulsar_core::sysfs::{read_file, write_file};
        for (p, value, level) in &self.0 {
            // A later system indication owns any channel it changed.
            if read_file(p).is_some_and(|v| v.trim() == level) {
                write_file(p, value);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn green_only_while_listening() {
        use std::fs;
        let dir = std::env::temp_dir().join(format!("jacob-ready-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let name = dir.to_str().unwrap();
        for channel in [
            "green:ring1",
            "green:ring2",
            "green:ring3",
            "red:ring1",
            "white:clock",
        ] {
            let path = dir.join(format!("mini2:{channel}"));
            fs::create_dir(&path).unwrap();
            fs::write(path.join("brightness"), "0\n").unwrap();
            fs::write(path.join("max_brightness"), "9\n").unwrap();
            let trigger = if channel == "green:ring3" {
                "none [timer]"
            } else {
                "[none] timer"
            };
            fs::write(path.join("trigger"), trigger).unwrap();
        }
        let read = |c: &str| fs::read_to_string(dir.join(format!("mini2:{c}/brightness"))).unwrap();
        assert!(super::ReadyLight::at(name, || false).is_none());
        let light = super::ReadyLight::at(name, || true).unwrap();
        assert_eq!(read("green:ring1"), "3\n");
        assert_eq!(read("green:ring2"), "3\n");
        for c in ["green:ring3", "red:ring1", "white:clock"] {
            assert_eq!(read(c), "0\n");
        }
        fs::write(dir.join("mini2:green:ring2/brightness"), "5\n").unwrap();
        drop(light);
        assert_eq!(read("green:ring1"), "0\n");
        assert_eq!(read("green:ring2"), "5\n");
        fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn bounded_fixed_notes() {
        for (first, ms, peak) in [(true, 265, 6490), (false, 158, 1712)] {
            let v = super::invitation(first);
            assert_eq!(v.len(), ms * 96);
            assert_eq!((v[0], v[v.len() - 1]), (0, 0));
            assert_eq!(v.iter().map(|x| x.abs()).max(), Some(peak));
            assert!(v.chunks_exact(2).all(|c| c[0] == c[1]));
        }
    }
}
