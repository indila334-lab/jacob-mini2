"""Offline educational conversation state model; no device or network access."""
from enum import Enum, auto


class State(Enum):
    IDLE = auto()
    LISTENING = auto()
    RELEASING = auto()
    PLAYING = auto()


class Session:
    def __init__(self):
        self.state = State.IDLE

    def activate(self):
        self._transition(State.IDLE, State.LISTENING)

    def end_speech(self):
        self._transition(State.LISTENING, State.RELEASING)

    def source_finished(self, success):
        if self.state is not State.RELEASING:
            raise RuntimeError("Unexpected source completion")
        self.state = State.PLAYING if success else State.IDLE

    def playback_finished(self):
        self._transition(State.PLAYING, State.IDLE)

    def cancel(self):
        self.state = State.IDLE

    def _transition(self, expected, target):
        if self.state is not expected:
            raise RuntimeError(f"Expected {expected.name}, got {self.state.name}")
        self.state = target
