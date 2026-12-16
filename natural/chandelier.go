package main

import "strings"

// Only the fresh, opt-in RAM trial can request a post-restore action.
// No device selection, power change or spoken success occurs on the speaker.
func chandelierIntent(text string) string {
	s := strings.ToLower(strings.TrimSpace(text))
	s = strings.TrimSuffix(strings.TrimSuffix(s, "."), "!")
	switch strings.Join(strings.Fields(s), " ") {
	case "включи люстру":
		return "REQUEST_ON"
	case "выключи люстру":
		return "REQUEST_OFF"
	}
	return "REQUEST_CANCEL"
}
