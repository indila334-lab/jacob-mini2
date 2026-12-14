package main

import (
	"math"
	"os/exec"
	"testing"
	"time"
)

func TestQuietSyntheticSpeech(t *testing.T) {
	if _, e := exec.LookPath("ffmpeg"); e != nil {
		t.Skip("requires ffmpeg flite")
	}
	raw, e := exec.Command("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "flite=text='Can you tell me what makes a snowflake fall so slowly and why does it look white in sunlight'", "-ar", "16000", "-ac", "1", "-f", "s16le", "-").Output()
	if e != nil {
		t.Fatal(e)
	}
	for _, scale := range []float64{1, 100, 500, 2000} {
		var seg segment
		onset := -1
		i := 0
		for ; i+1920 <= len(raw); i += 1920 {
			f := decodeFrame(raw[i : i+1920])
			for j, v := range f {
				f[j] = int16(math.Round(float64(v) / scale))
			}
			if seg.feed(&f) {
				t.Fatalf("premature end scale=%v at %d/%d", scale, i, len(raw))
			}
			if onset < 0 && seg.active {
				onset = i / 1920
			}
		}
		if onset < 0 {
			t.Fatal("lost quiet speech")
		}
		quiet := frame{}
		for i = 0; i < 22; i++ {
			if seg.feed(&quiet) {
				break
			}
		}
		if i == 22 {
			t.Fatal("did not terminate on silence")
		}
		t.Logf("gain 1/%.0f onset %v end tail %v", scale, time.Duration(onset)*packetDuration, time.Duration(i+1)*packetDuration)
	}
}
