import unittest
from examples.session_model import Session, State


class SessionModelTests(unittest.TestCase):
    def test_normal_turn(self):
        session = Session()
        session.activate()
        session.end_speech()
        self.assertEqual(session.state, State.RELEASING)
        session.source_finished(True)
        self.assertEqual(session.state, State.PLAYING)
        session.playback_finished()
        self.assertEqual(session.state, State.IDLE)

    def test_early_completion_rejected(self):
        session = Session()
        session.activate()
        with self.assertRaises(RuntimeError):
            session.source_finished(True)
        self.assertEqual(session.state, State.LISTENING)

    def test_playback_before_release_rejected(self):
        session = Session()
        session.activate()
        session.end_speech()
        with self.assertRaises(RuntimeError):
            session.playback_finished()
        self.assertEqual(session.state, State.RELEASING)

    def test_source_error(self):
        session = Session()
        session.activate()
        session.end_speech()
        session.source_finished(False)
        self.assertEqual(session.state, State.IDLE)

    def test_cancel_all_active_states(self):
        for events in [[], ["end_speech"], ["end_speech", "release"]]:
            with self.subTest(events=events):
                session = Session()
                session.activate()
                for event in events:
                    if event == "release":
                        session.source_finished(True)
                    else:
                        session.end_speech()
                session.cancel()
                self.assertEqual(session.state, State.IDLE)


if __name__ == "__main__":
    unittest.main()
