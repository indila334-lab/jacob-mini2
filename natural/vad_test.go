package main

import (
	"crypto/sha256"
	"encoding/binary"
	"fmt"
	"math"
	"os"
	"testing"
)

// ONNX Runtime 1.23.2, original 16 kHz op15 weights, zero initial state.
// Deterministic generated test samples, no conversation or private audio.
func TestVADIndependentReference(t *testing.T) {
	if fmt.Sprintf("%x", sha256.Sum256(vadWeights)) != "71e39acc6e23f8d18313c078b5c25efc8fca027d02f6578c01488f9ccfbba4c0" {
		t.Fatal("weights")
	}
	expected := []float32{0.1291995, 0.1103719, 0.0473178, 0.4492217, 0.2607406, 0.2115533, 0.09358412, 0.04792774, 0.03762186, 0.03624445, 0.02135199, 0.01537642, 0.01614147, 0.01305789, 0.08135036, 0.194114, 0.1212223, 0.06152818, 0.03823084, 0.03708756, 0.03291306, 0.02960408, 0.02713713, 0.02411532}
	var m speechMemory
	var buf [512]float32
	seed := uint32(91)
	for block, want := range expected {
		for i := range buf {
			seed = seed*1664525 + 1013904223
			sample := int(seed>>24) - 128
			if block >= 3 && block < 14 {
				sample += ((block*len(buf)+i)%81 - 40) * 12
			}
			buf[i] = float32(sample) / 4096
		}
		got := sharedSpeechNet().infer(&m, &buf)
		if !(math.Abs(float64(got-want)) < .005) {
			t.Fatalf("window=%d got=%.6f want=%.6f", block, got, want)
		}
	}
}

func TestVADExternalReference(t *testing.T) {
	path := os.Getenv("JACOB_VAD_REFERENCE")
	if path == "" {
		t.Skip("external synthetic ONNX comparison")
	}
	file, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	var worst, sum float64
	blocks, changed, changedKeep := 0, 0, 0
	for clip := 0; clip < 24; clip++ {
		var m speechMemory
		var count uint32
		if e := binary.Read(file, binary.LittleEndian, &count); e != nil || count == 0 {
			t.Fatal(e)
		}
		for range count {
			var data [513]float32
			if err = binary.Read(file, binary.LittleEndian, &data); err != nil {
				t.Fatal(err)
			}
			got := sharedSpeechNet().infer(&m, (*[512]float32)(data[1:]))
			diff := math.Abs(float64(got - data[0]))
			if (got >= .5) != (data[0] >= .5) {
				changed++
			}
			if (got >= .35) != (data[0] >= .35) {
				changedKeep++
			}
			sum += diff
			worst = max(worst, diff)
			blocks++
		}
	}
	t.Logf("clips=24 blocks=%d mean=%g max=%g changed_at_0.5=%d changed_at_0.35=%d", blocks, sum/float64(blocks), worst, changed, changedKeep)
	if !(worst < 0.015 && sum/float64(blocks) < .001) {
		t.Fatal("reference divergence")
	}
}

func TestVADGainAndInput(t *testing.T) {
	var x, y activityMeter
	f := tone(1)
	g := f
	for i := range g {
		g[i] *= 8000
	}
	for range 24 {
		original := g
		a, b := x.measure(&f), y.measure(&g)
		if math.Abs(float64(a-b)) > .001 || g != original {
			t.Fatal("gain or original samples affected", a, b)
		}
	}
}

func BenchmarkVADPacket(b *testing.B) {
	var v activityMeter
	f := tone(1)
	v.measure(&f)
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		v.measure(&f)
	}
}
