package main

import "testing"

func TestPauseWithIsolatedNoise(t *testing.T) {
	// Each small tick labels one 20 ms slice. The old timer resets for
	// every tick, even though no sustained speech resumed.
	for _, scale := range []int16{1, 2000} {
		s := segment{}
		word := tone(scale)
		for i := 0; i < 10; i++ {
			if s.feed(&word) {
				t.Fatal("cut initial word")
			}
		}
		for i := 0; i < 20; i++ {
			var f frame
			if i == 4 || i == 14 {
				copy(f[320:640], word[:320])
			}
			done := s.feed(&f)
			if done != (i == 19) {
				t.Fatalf("after %d ms, scale=%d, ended=%v", (i+1)*60, scale, done)
			}
		}
	}
}

func TestPauseProtectsReturningSpeech(t *testing.T) {
	for _, resumed := range [][]int{{32, 33}, {29, 30}, {22, 26}, {58}, {7, 20, 42}} {
		s := segment{}
		f := tone(1)
		for i := 0; i < 8; i++ {
			s.feed(&f)
		}
		for i := 0; i < 20; i++ {
			var chunk frame
			for _, slice := range resumed {
				if slice/3 == i {
					copy(chunk[320*(slice%3):], f[:320])
				}
			}
			if s.feed(&chunk) {
				t.Fatalf("cut returning speech %v at packet %d", resumed, i)
			}
		}
	}
}
