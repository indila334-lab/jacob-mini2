package main

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"testing"
)

func TestInvitation(t *testing.T) {
	for i, duration := range []int{265, 158} {
		pcm := invitation(i == 0)
		maxSample := 0
		if len(pcm) != duration*48*4 {
			t.Fatal("length")
		}
		for j := 0; j < len(pcm); j += 4 {
			x, y := int(int16(binary.LittleEndian.Uint16(pcm[j:]))), int(int16(binary.LittleEndian.Uint16(pcm[j+2:])))
			if x != y {
				t.Fatal("stereo")
			}
			if (j == 0 || j == len(pcm)-4) && x != 0 {
				t.Fatal("edge click")
			}
			maxSample = max(maxSample, x, -x)
		}
		if maxSample < 1000 || maxSample > 3000 {
			t.Fatal("gain", maxSample)
		}
		t.Logf("duration=%dms peak=%d", duration, maxSample)
		if folder := os.Getenv("JACOB_TEST_CUES"); folder != "" {
			name := []string{"wake", "next"}[i]
			if err := os.WriteFile(filepath.Join(folder, name+".pcm"), pcm, 0600); err != nil {
				t.Fatal(err)
			}
		}
	}
}

func TestActionButtonFormats(t *testing.T) {
	for _, size := range []int{16, 24} {
		for _, tc := range []struct {
			event, code uint16
			value       uint32
			want        bool
		}{
			{1, 582, 1, true}, {1, 582, 0, false}, {1, 582, 2, false}, {1, 115, 1, false}, {1, 114, 1, false}, {1, 113, 1, false}, {3, 582, 1, false},
		} {
			buf := make([]byte, 2*size)
			v := buf[2*size-8:]
			binary.LittleEndian.PutUint16(v, tc.event)
			binary.LittleEndian.PutUint16(v[2:], tc.code)
			binary.LittleEndian.PutUint32(v[4:], tc.value)
			if isTalk(buf, size) != tc.want || isTalk(buf[:len(buf)-1], size) {
				t.Fatal(size, tc)
			}
		}
	}
}
