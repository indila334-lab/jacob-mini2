package main

import "strings"

// Classify only the first nonempty STT event. Neither the transcript nor an
// arbitrary substring is included in progress events or the saved outcome.
func chandelierIntent(text string) (string, string) {
	s := strings.Join(strings.Fields(strings.ToLower(text)), " ")
	if strings.ContainsAny(s, "?？") {
		return "REQUEST_CANCEL", "HEARD_QUESTION"
	}
	s = strings.TrimRight(s, ".!…")
	for _, name := range []string{"джейкоб", "джекоб", "жейков", "пейков", "мейков"} {
		if strings.HasPrefix(s, name+", ") || strings.HasPrefix(s, name+" ") {
			s = strings.TrimPrefix(strings.TrimPrefix(s, name+", "), name+" ")
			break
		}
	}
	for _, prefix := range []string{"пожалуйста, ", "пожалуйста ", "можешь "} {
		if strings.HasPrefix(s, prefix) {
			s = strings.TrimPrefix(s, prefix)
			break
		}
	}
	s = strings.TrimSuffix(strings.TrimSuffix(s, ", пожалуйста"), " пожалуйста")
	s = strings.ReplaceAll(s, ", пожалуйста, ", " ")
	switch s {
	case "включи люстру", "включи свет на люстре", "зажги люстру":
		return "REQUEST_ON", "HEARD_ON"
	case "выключи люстру", "выключи свет на люстре", "погаси люстру":
		return "REQUEST_OFF", "HEARD_OFF"
	}
	// These hints are never a basis for a light action.
	lamp, verb := false, false
	for _, word := range strings.Fields(s) {
		switch strings.Trim(word, ",.!…") {
		case "не", "нет", "отмена", "отмени", "стоп", "закончили":
			return "REQUEST_CANCEL", "HEARD_STOP"
		case "люстра", "люстру", "люстры", "люстре":
			lamp = true
		case "выключи", "включи", "зажги", "погаси":
			verb = true
		}
	}
	switch {
	case lamp && verb:
		return "REQUEST_CANCEL", "HEARD_EXTRA"
	case lamp:
		return "REQUEST_CANCEL", "HEARD_LAMP"
	case verb:
		return "REQUEST_CANCEL", "HEARD_VERB"
	default:
		return "REQUEST_CANCEL", "HEARD_OTHER"
	}
}
