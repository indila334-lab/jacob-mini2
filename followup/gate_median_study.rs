// SPDX-License-Identifier: AGPL-3.0-only
// OFFLINE STANDALONE STUDY. The live R4diag gate is NOT modified by this file.
// 16 calibration frame levels represent mean absolute PCM amplitude, not PCM.
const FRAME_COUNT: usize = 16;
const ABS_MIN: u64 = 12;
const START_STREAK: usize = 3;

pub fn mean_threshold(levels: [u64;FRAME_COUNT]) -> u64 {
    (levels.iter().sum::<u64>() / FRAME_COUNT as u64).saturating_mul(2).max(ABS_MIN)
}
pub fn median_threshold(mut levels: [u64;FRAME_COUNT]) -> u64 {
    levels.sort_unstable();
    let m = (levels[7] + levels[8]) / 2;
    (m * 2).max(ABS_MIN)
}
pub fn has_sustained_onset(levels: &[u64], threshold:u64) -> bool {
    let mut consecutive=0;
    for &level in levels {
        if level>=threshold { consecutive+=1; } else { consecutive=0; }
        if consecutive>=START_STREAK {return true;}
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn observed_shape_one_large_spike_poisoned_mean_but_not_median(){
        // Same 16-frame aggregate statistics as owner log: min=0, peak=1677,
        // truncated mean=133 (1677+451)/16; actual distribution UNKNOWN.
        let mut cal=[0u64;16]; cal[0]=1677;cal[1]=451;
        assert_eq!(cal.iter().sum::<u64>()/16,133);
        assert!(mean_threshold(cal)>37);
        assert_eq!(median_threshold(cal),12);
        assert!(!has_sustained_onset(&[37,37,37,37],mean_threshold(cal)));
        assert!(has_sustained_onset(&[37,37,37,37],median_threshold(cal)));
    }
    #[test] fn silence_after_spike_never_starts(){
        let mut cal=[0u64;16];cal[0]=1677;cal[1]=451;
        assert!(!has_sustained_onset(&vec![0;1000],median_threshold(cal)));
    }
    #[test] fn two_frame_pop_is_rejected(){
        let mut cal=[0u64;16];cal[0]=1677;
        assert!(!has_sustained_onset(&[0,1000,1000,0,0],median_threshold(cal)));
    }
    #[test] fn regular_background_does_not_trigger(){
        let cal=[25u64;16];
        assert_eq!(median_threshold(cal),50);
        assert!(!has_sustained_onset(&[40;200],median_threshold(cal)));
    }
    #[test] fn moderate_voice_on_normal_background_starts(){
        let cal=[25u64;16];
        assert!(has_sustained_onset(&[40,80,80,80],median_threshold(cal)));
    }
    #[test] fn median_resists_less_than_half_corrupted_frames(){
        let mut cal=[2u64;16];cal[..7].fill(4000);
        assert_eq!(median_threshold(cal),12);
    }
    #[test] fn median_cannot_fix_weak_input_below_absolute_minimum(){
        let cal=[0u64;16];
        assert!(!has_sustained_onset(&[11;100],median_threshold(cal)));
    }
    #[test] fn median_cannot_distinguish_sustained_noise_from_speech(){
        let cal=[0u64;16];
        // Quantitative demonstration of the inherent limitation of energy gate.
        assert!(has_sustained_onset(&[12;3],median_threshold(cal)));
        // Need VAD/other evidence for production, not simply median.
    }
}
