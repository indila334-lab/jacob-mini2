package main

import "math"

// A room can return the very end of our local G5 chime after ALSA drains.
// Its strongest component is 783.9909 Hz in both invitations. A match can
// only defer the onset decision, never edit PCM or gate an active question.
const bellHz = 783.9909

var bellCoeff = 2 * math.Cos(2*math.Pi*bellHz/16000)

// Estimate the fraction of energy at the last note using the Goertzel
// recurrence on short slices. This follows phase changes between reflections
// and is independent of the gain. No audio leaves this function.
func invitationTail(f *frame) bool {
	n := len(f)
	for n > 0 && f[n-1] == 0 {
		n--
	}
	if n == 0 {
		return false
	}
	// An isolated start transient shorter than two periods, followed only
	// by exact zeroes, cannot establish a spoken question by itself.
	if float64(n) < 2*16000.0/bellHz {
		return true
	}
	var matched, total float64
	const width = 80 // 5 ms, about four cycles of the final note
	for i := 0; i < n; i += width {
		chunk := f[i:min(i+width, n)]
		var mean float64
		for _, s := range chunk {
			mean += float64(s)
		}
		mean /= float64(len(chunk))
		var a, b float64
		for _, s := range chunk {
			v := float64(s) - mean
			total += v * v
			a, b = v+bellCoeff*a-b, a
		}
		matched += 2 * (a*a + b*b - bellCoeff*a*b) / float64(len(chunk))
	}
	return total > 0 && 3*matched >= 2*total
}
