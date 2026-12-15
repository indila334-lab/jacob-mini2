package main

// 16 kHz streaming inference for the Silero VAD 6.3 op15 model.
// See vad/LICENSE and vad/pack.py. No external runtime, file reads or network.
// The shared network is immutable. Audio, gain and recurrent state are local
// to one post-cue acquisition and are never reused for the next turn.

import (
	_ "embed"
	"encoding/binary"
	"math"
	"sync"
)

//go:embed vad/silero.q16
var vadWeights []byte

type affine struct {
	bias, weights []float32
	width         int
}

type speechNet struct {
	window [256]float32
	roots  [128]complex64
	layers [6]affine
}

var sharedSpeechNet = sync.OnceValue(func() *speechNet {
	if len(vadWeights) != 458764 || string(vadWeights[:4]) != "JV16" {
		panic("invalid embedded VAD model")
	}
	net := new(speechNet)
	for i := range net.window {
		ang := 2 * math.Pi * float64(i) / 256
		s, c := math.Sincos(ang)
		net.window[i] = float32(.5 - .5*c)
		if i < len(net.roots) {
			net.roots[i] = complex(float32(c), float32(-s))
		}
	}
	raw := vadWeights[4:]
	for i, shape := range [][2]int{{387, 128}, {384, 64}, {192, 64}, {64, 128}, {256, 512}, {128, 1}} {
		n, m := shape[0], shape[1]
		l := affine{make([]float32, m), make([]float32, n*m), n}
		for j := 0; j < m; j++ {
			l.bias[j] = math.Float32frombits(binary.LittleEndian.Uint32(raw))
			scale := math.Float32frombits(binary.LittleEndian.Uint32(raw[4:]))
			raw = raw[8:]
			for k := range n {
				l.weights[j*n+k] = float32(int16(binary.LittleEndian.Uint16(raw))) * scale
				raw = raw[2:]
			}
		}
		net.layers[i] = l
	}
	if len(raw) != 0 {
		panic("VAD model length")
	}
	return net
})

// One row-major multiply, unrolled to limit dependencies on ARMv7.
func (l *affine) apply(x, y []float32, rectify bool) {
	x = x[:l.width]
	end := len(x) / 4 * 4
	for i, b := range l.bias {
		w := l.weights[i*l.width : (i+1)*l.width]
		a, c, d := float32(0), float32(0), float32(0)
		for k := 0; k < end; k += 4 {
			a += x[k] * w[k]
			b += x[k+1] * w[k+1]
			c += x[k+2] * w[k+2]
			d += x[k+3] * w[k+3]
		}
		v := (a + b) + (c + d)
		for k := end; k < len(x); k++ {
			v += x[k] * w[k]
		}
		if rectify {
			v = max(v, 0)
		}
		y[i] = v
	}
}

func (n *speechNet) spectrum(block, dst []float32) {
	var fft [256]complex64
	j := 0
	for i, w := range n.window {
		fft[j] = complex(block[i]*w, 0)
		for bit := 128; bit != 0; bit >>= 1 {
			j ^= bit
			if j&bit != 0 {
				break
			}
		}
	}
	for width := 2; width <= len(fft); width *= 2 {
		half := width / 2
		for i := 0; i < len(fft); i += width {
			for k := 0; k < half; k++ {
				a, b := fft[i+k], fft[i+k+half]*n.roots[k*(len(fft)/width)]
				fft[i+k], fft[i+k+half] = a+b, a-b
			}
		}
	}
	for k, z := range fft[:129] {
		dst[k] = float32(math.Sqrt(float64(real(z)*real(z) + imag(z)*imag(z))))
	}
}

type speechMemory struct {
	h, c     [128]float32
	previous [64]float32
}

func logistic(x float32) float32 { return float32(1 / (1 + math.Exp(-float64(x)))) }

func (n *speechNet) infer(m *speechMemory, block *[512]float32) float32 {
	// 64 samples of left context, 512 new samples, right reflection pad.
	var wave [640]float32
	copy(wave[:64], m.previous[:])
	copy(wave[64:576], block[:])
	copy(m.previous[:], block[448:])
	for i := range 64 {
		wave[576+i] = wave[574-i]
	}
	// The unused rows are zero padding. Lengths: 4 -> 4 -> 2 -> 1 -> 1.
	var freq [6 * 129]float32
	var a [6 * 128]float32
	var b [4 * 64]float32
	for i := range 4 {
		n.spectrum(wave[128*i:], freq[129*(i+1):])
	}
	for i := range 4 {
		n.layers[0].apply(freq[129*i:], a[128*(i+1):], true)
	}
	for i := range 2 {
		n.layers[1].apply(a[256*i:], b[64*(i+1):], true)
	}
	var inner [64]float32
	var joined [256]float32
	n.layers[2].apply(b[:], inner[:], true)
	n.layers[3].apply(inner[:], joined[:128], true)
	copy(joined[128:], m.h[:])
	var gates [512]float32
	n.layers[4].apply(joined[:], gates[:], false)
	for i := range m.h {
		input, forget, candidate, output := gates[i], gates[i+128], gates[i+256], gates[i+384]
		m.c[i] = logistic(forget)*m.c[i] + logistic(input)*float32(math.Tanh(float64(candidate)))
		m.h[i] = logistic(output) * float32(math.Tanh(float64(m.c[i])))
		joined[i] = max(0, m.h[i])
	}
	var logit [1]float32
	n.layers[5].apply(joined[:128], logit[:], false)
	return logistic(logit[0])
}

type activityMeter struct {
	memory   speechMemory
	pending  [512]float32
	used     int
	envelope float32
}

// The model receives a scale-normalized COPY. The original PCM goes to the
// existing encoder byte-for-byte. There is no minimum microphone level.
func (v *activityMeter) measure(f *frame) float32 {
	peak := float32(0)
	for _, sample := range f {
		v.pending[v.used] = float32(sample)
		v.used++
		if v.used != len(v.pending) {
			continue
		}
		v.envelope *= .98
		for _, value := range v.pending {
			v.envelope = max(v.envelope, value, -value)
		}
		if v.envelope > 0 {
			gain := .25 / v.envelope
			for i := range v.pending {
				v.pending[i] *= gain
			}
		}
		peak = max(peak, sharedSpeechNet().infer(&v.memory, &v.pending))
		v.used = 0
	}
	return peak
}
