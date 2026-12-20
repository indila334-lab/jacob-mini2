package main

// On-device Russian keyword detector. The model uses a small,
// fixed set of convolution and affine weights from wake/train.py. Nothing here
// calls the network, records a voice or depends on a microphone level.
import (
	_ "embed"
	"encoding/binary"
	"math"
)

//go:embed wake/jacob.f32
var keywordData []byte

const (
	spectrumSize = 512
	hopSamples   = 320
	bands        = 24
	steps        = 48
	modelFloats  = 16089
)

// Only the analysis window and the recent mel powers live across PCM packets.
// The keyword PCM is never reused as pre-roll for a question.
type keyword struct {
	pcm               [spectrumSize]int16
	n, filled, stride int
	powers            [steps][bands]float32
	roots             [spectrumSize / 2]complex128
	window            [spectrumSize]float64
	bank              [spectrumSize/2 + 1][bands]float32
	weights           [modelFloats]float32
	a, b              [steps * bands]float32
	alignment
}

// Keep the original 60 ms grid and its score independent. For candidate
// syllables only, try the same pair test at offsets of 20 and 40 ms.
// Scores from different grids or across a skipped window never form a pair.
type alignment struct {
	last      [3]float32
	remaining int
}

func (a *alignment) observe(phase int, score float32) float32 {
	if phase == 0 {
		if score > 0 {
			a.remaining = 3
		} else if a.remaining > 0 {
			a.remaining--
		}
	} else if a.remaining == 0 {
		score = -1000
	}
	pair := min(a.last[phase], score)
	a.last[phase] = score
	return pair
}

//go:embed wake/house3.f32
var houseKeywordData []byte

func newKeyword() *keyword      { return keywordFrom(keywordData) }
func newHouseKeyword() *keyword { return keywordFrom(houseKeywordData) }
func keywordFrom(data []byte) *keyword {
	if len(data) != modelFloats*4 {
		return nil
	}
	d := &keyword{}
	for i := range d.last {
		d.last[i] = -1000
	}
	for i := range d.weights {
		d.weights[i] = math.Float32frombits(binary.LittleEndian.Uint32(data[4*i:]))
	}
	for i := range d.window {
		d.window[i] = .5 - .5*math.Cos(2*math.Pi*float64(i)/(spectrumSize-1))
	}
	for k := range d.roots {
		sin, cos := math.Sincos(-2 * math.Pi * float64(k) / spectrumSize)
		d.roots[k] = complex(cos, sin)
	}
	var hz [bands + 2]float64
	low, high := math.Log1p(80./700), math.Log1p(7400./700)
	for j := range hz {
		hz[j] = 700 * math.Expm1(low+(high-low)*float64(j)/(bands+1))
	}
	for k := range d.bank {
		f := float64(k) * 16000 / spectrumSize
		for j := range d.bank[k] {
			d.bank[k][j] = float32(max(0., min((f-hz[j])/(hz[j+1]-hz[j]), (hz[j+2]-f)/(hz[j+2]-hz[j+1]))))
		}
	}
	return d
}

func (d *keyword) spectrum() (power [bands]float32) {
	var x [spectrumSize]complex128
	mean := 0.
	for _, v := range d.pcm {
		mean += float64(v)
	}
	mean /= spectrumSize
	j := 0
	for i, v := range d.pcm {
		x[j] = complex((float64(v)-mean)/32768*d.window[i], 0)
		for bit := spectrumSize >> 1; bit != 0; bit >>= 1 {
			j ^= bit
			if j&bit != 0 {
				break
			}
		}
	}
	for width := 2; width <= spectrumSize; width *= 2 {
		for i := 0; i < spectrumSize; i += width {
			for k := 0; k < width/2; k++ {
				a, b := x[i+k], x[i+k+width/2]*d.roots[k*(spectrumSize/width)]
				x[i+k], x[i+k+width/2] = a+b, a-b
			}
		}
	}
	for i, bank := range d.bank {
		mag := float32(real(x[i])*real(x[i]) + imag(x[i])*imag(x[i]))
		for k, w := range bank {
			power[k] += w * mag
		}
	}
	return power
}

// Train uses PyTorch [output][input][kernel]. Activations here are [time][channel].
func convolution(in, out, weights []float32, length, channels, outputs, kernel int) []float32 {
	size := channels * outputs * kernel
	bias := weights[size : size+outputs]
	for t := 0; t < length/2; t++ {
		for o := 0; o < outputs; o++ {
			sum := bias[o]
			for k := 0; k < kernel; k++ {
				p := 2*t + k - kernel/2
				if p < 0 || p >= length {
					continue
				}
				offset := o*channels*kernel + k
				for j, x := range in[p*channels : (p+1)*channels] {
					sum += x * weights[offset+j*kernel]
				}
			}
			out[t*outputs+o] = max(sum, 0)
		}
	}
	return weights[size+outputs:]
}

func (d *keyword) score() float32 {
	var peak float32
	for i := range d.powers {
		for _, x := range d.powers[i] {
			peak = max(peak, x)
		}
	}
	if peak == 0 {
		return -1000
	}
	for i, row := range d.powers {
		for k, x := range row {
			d.a[i*bands+k] = float32(math.Log(float64(max(x/peak, 1.e-6)))*.25 + 2)
		}
	}
	w := convolution(d.a[:], d.b[:], d.weights[:], 48, 24, 24, 5)
	w = convolution(d.b[:], d.a[:], w, 24, 24, 32, 5)
	w = convolution(d.a[:], d.b[:], w, 12, 32, 32, 3)
	// Flatten in the training layout [channel][time] before the hidden layer.
	const hidden, flat = 32, 32 * 6
	end := w[flat*hidden+hidden:]
	result := end[hidden]
	for j := 0; j < hidden; j++ {
		sum := w[flat*hidden+j]
		for c := 0; c < 32; c++ {
			for t := 0; t < 6; t++ {
				sum += w[j*flat+c*6+t] * d.b[t*32+c]
			}
		}
		result += max(sum, 0) * end[j]
	}
	return result
}

// Keep NAME_PEAK on the original grid, even when a shifted pair matched.
func (d *keyword) push(f *frame) wakeScore {
	result := wakeScore{primary: -1000, shifted: -1000}
	for _, sample := range f {
		d.pcm[d.n] = sample
		d.n++
		if d.n < spectrumSize {
			continue
		}
		if d.filled == steps {
			copy(d.powers[:], d.powers[1:])
			d.filled--
		}
		d.powers[d.filled] = d.spectrum()
		d.filled++
		copy(d.pcm[:], d.pcm[hopSamples:])
		d.n -= hopSamples
		if d.filled < steps {
			continue
		}
		if d.stride == 0 {
			result.primary = d.observe(0, d.score())
		} else if d.remaining > 0 {
			result.shifted = max(result.shifted, d.observe(d.stride, d.score()))
		} else {
			d.observe(d.stride, -1000)
		}
		d.stride = (d.stride + 1) % 3
	}
	return result
}
