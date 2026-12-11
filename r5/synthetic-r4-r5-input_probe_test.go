package main

// OFFLINE ONLY: compiled twice, once against the pinned R4diag Go supervisor
// and once against the R5 supervisor, using exactly the same legacy Go
// transport blob. No device, cloud, ALSA, microphone or user audio is needed.
// This does not claim to measure phone/SSH timing.
import (
    "fmt"
    "strings"
    "testing"
)

func syntheticFrame(level int16) []int16 {
    pcm := make([]int16, 960) // one 60ms 16kHz S16LE frame
    for i := range pcm { pcm[i] = level }
    return pcm
}

func TestR4R5ExactSyntheticInputToManualStop(t *testing.T) {
    // All values are invented fixtures for reproducibility, not recordings.
    for _, tc := range []struct {
        name string
        level func(int) int16
    }{
        {"small_r4like", func(i int) int16 {
            if i < 6 { return 39 }; return 4
        }},
        {"near_zero_r5like", func(i int) int16 {
            if i < 2 { return 1 }; return 0
        }},
        {"continuous_quiet", func(i int) int16 { return 16 }},
    } {
        detector := autoAckSpeechEnd{}
        stopped := 0
        why := ""
        for i:=0; i<autoAckInputMax; i++ {
            end, reason := detector.accept(syntheticFrame(tc.level(i)))
            if end {
                stopped=i+1
                why=reason
                break
            }
        }
        if stopped!=autoAckInputMax || why!="fallback" {
            t.Fatalf("%s stopped at %d reason=%q, expected fallback after %d frames",
                tc.name,stopped,why,autoAckInputMax)
        }
        summary:=detector.numericSummary()
        for _,marker:=range []string{"INPUT_NUMERIC_FRAMES=120","INPUT_NUMERIC_VOICED=0"} {
            if !strings.Contains(summary,marker) { t.Fatalf("%s lost %s in %q",tc.name,marker,summary) }
        }
        // Model the moment listen.stop is emitted AFTER frame 120, using
        // actual detector result but ideal nominal 60ms packet cadence.
        fmt.Printf("SYNTH_INPUT case=%s frames=%d stop_ms=%d reason=%s %s\n",
            tc.name,stopped,stopped*60,why,summary)
    }
}
