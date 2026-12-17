package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// Use the same synthetic signals as TestKeywordReference, but remove the
// 960 ms of silence that reference.py puts before every example.
func TestNameAtReady(t *testing.T) {
	dir := os.Getenv("JACOB_TEST_CORPUS")
	if dir == "" {
		t.Skip("no synthetic corpus")
	}
	var examples []struct {
		Name     string
		Positive bool
	}
	b, err := os.ReadFile(filepath.Join(dir, "reference.json"))
	if err != nil || json.Unmarshal(b, &examples) != nil || len(examples) == 0 {
		t.Fatal("reference")
	}
	var pos, neg, old, early, oldFalse, earlyFalse, lost, addedFalse int
	for _, x := range examples {
		raw, err := os.ReadFile(filepath.Join(dir, x.Name))
		if err != nil || len(raw) < 30720 {
			t.Fatal(x.Name)
		}
		a, b := newKeyword(), newReadySpotter(newKeyword())
		var before, after bool
		for r := raw[30720:]; len(r) >= 1920; r = r[1920:] {
			f := decodeFrame(r[:1920])
			before = before || a.push(&f).matched()
			after = after || b.push(&f).matched()
		}
		if x.Positive {
			pos++
			if before {
				old++
			}
			if after {
				early++
			}
			if before && !after {
				lost++
			}
		} else {
			neg++
			if before {
				oldFalse++
			}
			if after {
				earlyFalse++
			}
			if !before && after {
				addedFalse++
			}
		}
	}
	t.Logf("onset positives %d to %d of %d, lost %d; false %d to %d of %d, added %d", old, early, pos, lost, oldFalse, earlyFalse, neg, addedFalse)

	if lost != 0 || addedFalse != 0 || early <= old {
		t.Fatal("check onset regression")
	}
}

func TestReadySpotterDropsInitialContext(t *testing.T) {
	a, b := newKeyword(), newReadySpotter(newKeyword())
	var quiet frame
	for i := 0; i < 45; i++ {
		f := quiet
		if i >= 17 {
			f = tone(int16(i))
		}
		got, want := b.push(&f), a.push(&f)
		if i < 17 && got.matched() {
			t.Fatal("quiet")
		}
		if i >= 17 && (b.initial != nil || got != want) {
			t.Fatal("changed normal detection")
		}
	}
}
