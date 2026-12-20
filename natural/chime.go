package main

import (
	"encoding/binary"
	"math"
)

// A very short original two-note invitation, followed on later turns by its
// last note alone. Synthesised at the player's native rate, no gain changes.
func invitation(first bool) []byte {
	const rate = 48000
	ms := 158
	if first {
		ms = 265
	}
	result := make([]byte, (rate/1000)*ms*4)
	for i := 0; i < len(result)/4; i++ {
		t := float64(i) / rate
		bell := func(start, duration, frequency, level float64) float64 {
			u := t - start
			if u <= 0 || u >= duration {
				return 0
			}
			phase := 2 * math.Pi * frequency * u
			attack := math.Min(u/.009, 1)
			tail := math.Min((duration-u)/.024, 1)
			env := math.Exp(-16*u) * (.5 - .5*math.Cos(math.Pi*attack)) * (.5 - .5*math.Cos(math.Pi*tail))
			return level * env * (math.Sin(phase) + .16*math.Sin(2.008*phase) + .04*math.Sin(3.005*phase))
		}
		v := bell(0, .15, 783.9909, 1850)
		if first {
			v = 3 * (bell(0, .145, 523.2511, 1820) + bell(.098, .16, 783.9909, 2020))
		}
		sample := uint16(int16(math.Round(v)))
		binary.LittleEndian.PutUint16(result[4*i:], sample)
		binary.LittleEndian.PutUint16(result[4*i+2:], sample)
	}
	return result
}
