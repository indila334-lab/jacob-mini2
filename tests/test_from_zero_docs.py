"""Regression checks for the public Mini 2 zero-to-Duo1 install documentation."""
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [
    "docs/INSTALL_FROM_ZERO.md",
    "docs/SSH_FROM_PC_TO_TERMUX.md",
    "docs/XIAOZHI_FIRST_BIND.md",
    "docs/MINI2_46_SUCCESSFUL_RECOVERY_2026-11-30.md",
    "docs/DUO1_PHONE_GUIDE.md",
    "docs/DUO1_KEEP.md",
    "docs/DUO1_SOUND_AND_VOICE.md",
]


class InstallGuides(unittest.TestCase):
    def test_all_navigation_targets_exist(self):
        for name in GUIDES:
            path = ROOT / name
            text = path.read_text()
            with self.subTest(page=name):
                self.assertTrue(text)
                for target in re.findall(r"(?<!!)\[[^]]+\]\(([^)]+)\)", text):
                    if target.startswith(("https://", "http://", "#", "mailto:")):
                        continue
                    rel = target.split("#", 1)[0].split("?", 1)[0]
                    if not rel:
                        continue
                    self.assertTrue((path.parent / rel).exists(),
                                    f"{name} links to missing {target}")

    def test_steps_and_private_paths(self):
        text = (ROOT / "docs/INSTALL_FROM_ZERO.md").read_text()
        for part in ("MINI2_46_SUCCESSFUL_RECOVERY", "SSH_FROM_PC_TO_TERMUX",
                     "XIAOZHI_FIRST_BIND", "DUO1_PHONE_GUIDE", "DUO1_KEEP"):
            self.assertIn(part, text)
        self.assertIn("BOOT=NEXT_BOOT", text)
        source = (ROOT / "tools/xiaozhi_first_bind.py").read_text()
        self.assertNotIn("ssl._create_unverified_context", source)
        self.assertNotIn("verify=False", source)
        self.assertNotIn("StrictHostKeyChecking=no",
                         (ROOT / "docs/SSH_FROM_PC_TO_TERMUX.md").read_text())

    def test_voice_and_cue_have_distinct_owners(self):
        ru = (ROOT / "README.md").read_text()
        en = (ROOT / "README_EN.md").read_text()
        cue = (ROOT / "docs/DUO1_SOUND_AND_VOICE.md").read_text()
        install = (ROOT / "docs/INSTALL_FROM_ZERO.md").read_text()
        self.assertIn("голос ответа выбирается в XiaoZhi", ru)
        self.assertIn("reply voice is selected in XiaoZhi", en)
        self.assertIn("DUO1_SOUND_AND_VOICE.md", install)
        for marker in ("XiaoZhi Console", "265 мс", "158 мс", "600 мс",
                       "BUSY_AUDIO", "Write()/Drain()", "natural/chime.go"):
            self.assertIn(marker, cue)

    def test_code_fences_balanced(self):
        for name in GUIDES:
            text = (ROOT / name).read_text()
            with self.subTest(page=name):
                self.assertEqual(text.count("```") % 2, 0)


if __name__ == "__main__":
    unittest.main()
