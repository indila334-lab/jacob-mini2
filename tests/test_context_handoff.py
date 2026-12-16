"""Advisory offline checks for chronological handoff; not a device/runtime gate."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / "docs" / "CURRENT_STATE.md"
TIMELINE = ROOT / "docs" / "ACTIVITY_TIMELINE.md"
START = ROOT / "docs" / "START_HERE.md"
README = ROOT / "README.md"
AGENTS = ROOT / "AGENTS.md"


class ContextHandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = CURRENT.read_text(encoding="utf-8")
        cls.timeline = TIMELINE.read_text(encoding="utf-8")
        cls.start = START.read_text(encoding="utf-8")
        cls.readme = README.read_text(encoding="utf-8")
        cls.agents = AGENTS.read_text(encoding="utf-8")

    def test_exactly_one_now(self):
        self.assertEqual(len(re.findall(r"(?m)^## СЕЙЧАС\b", self.current)), 1)
        self.assertEqual(self.current.count("### ОДИН СЛЕДУЮЩИЙ ШАГ"), 1)

    def test_current_has_clock_evidence_and_real_next_step(self):
        self.assertIn("13 декабря 2026, 03:44:50 МСК", self.current)
        self.assertIn("G2_R4DIAG_GO_ONLY_OK", self.current)
        self.assertIn("G2.4:", self.current)
        self.assertIn("baseline-630ef76f9fdbcfe97ddfc56f", self.current)
        self.assertIn("GO_EXIT=0 STOCK_RESTORE=confirmed", self.current)
        self.assertIn("Jacob-R5.py", self.current)

    def test_date_sections_reverse_sorted(self):
        dates = re.findall(r"(?m)^## (\d{1,2}) декабря (\d{4})\b", self.timeline)
        self.assertGreaterEqual(len(dates), 4)
        keys = [(int(year), 12, int(day)) for day, year in dates]
        self.assertEqual(keys, sorted(keys, reverse=True))
        self.assertIn(("15", "2026"), dates)
        current = re.search(r"(?m)^## СЕЙЧАС · (\d{1,2}) декабря (\d{4}),", self.current)
        self.assertIsNotNone(current)
        self.assertEqual(dates[0], current.groups())

    def test_explicit_phone_vs_device_and_history(self):
        for token in ("PHONE VERIFIED", "DEVICE VERIFIED", "CI", "HISTORY", "PLAN"):
            self.assertIn(token, self.timeline)
        self.assertIn("Это исторический снимок ДО", self.timeline)

    def test_start_links_and_single_live_source(self):
        for p in ("CURRENT_STATE.md", "ACTIVITY_TIMELINE.md", "TURQUOISE_BOUNDARIES.md"):
            self.assertIn(p, self.start)
        self.assertIn("один действующий статус", self.start.lower())
        self.assertIn("не гарантирует", self.start.lower())

    def test_readme_and_agents_point_to_same_entry(self):
        for content in (self.readme, self.agents):
            self.assertIn("docs/START_HERE.md", content)
            self.assertIn("docs/CURRENT_STATE.md", content)
            self.assertIn("docs/ACTIVITY_TIMELINE.md", content)

    def test_archival_snapshot_can_be_found(self):
        commit = "4ee70e01868af2a2c5c978b0550b8af80583cb00"
        self.assertIn(commit, self.current)
        self.assertIn(commit, self.start)

    def test_new_chat_not_claimed_automatic(self):
        self.assertIn("не гарантирует", self.start.lower())
        self.assertIn("НЕ", self.current)


if __name__ == "__main__":
    unittest.main()
