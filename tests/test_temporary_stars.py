"""Offline safety and syntax checks for the temporary Mini 2 star preview."""
from pathlib import Path
import subprocess
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "tools" / "mini2-stars-temporary.sh"
PHONE = Path(__file__).resolve().parents[1] / "tools" / "mini2-stars-from-termux.sh"


class TemporaryStars(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["sh", "-n", str(SOURCE)], check=True)

    def test_phone_bridge_keeps_ssh_verified(self):
        subprocess.run(["sh", "-n", str(PHONE)], check=True)
        s = PHONE.read_text()
        self.assertIn("StrictHostKeyChecking=yes", s)
        self.assertIn("BatchMode=yes", s)
        self.assertIn("467e47cbdbbd5908173aa0b60f5e433ae0412ae2", s)
        self.assertIn("root@$ip", s)
        self.assertNotIn("StrictHostKeyChecking=no", s)
        self.assertNotIn("UserKnownHostsFile=/dev/null", s)

    def test_bounded_and_restorable(self):
        s = SOURCE.read_text()
        self.assertIn("trap restore EXIT", s)
        self.assertIn('while [ "$tick" -lt 150 ]', s)
        self.assertIn("sleep 0.18", s)
        self.assertIn("STARS=RESTORED", s)
        self.assertIn("STARS=EXISTING_ANIMATION", s)
        for forbidden in ("mount -o remount", "systemctl", "reboot", "flash", "pkill",
                          "killall", "/etc/init.d/"):
            self.assertNotIn(forbidden, s)
        self.assertIn("mini2:white:clock", s)
        self.assertNotIn("mini2:red:ring", s)

    def test_percentages_and_varied_phases(self):
        brightness = set()
        for col in range(1, 5):
            period = {1: 37, 2: 41, 3: 43, 4: 47}[col]
            for idx in range((col - 1) * 7 + 1, col * 7 + 1):
                peak = 46 + (idx * 13) % 46
                for tick in range(150):
                    phase = (tick + idx * 7 + idx * idx * 3) % period
                    value = {0: peak // 10, 1: peak // 4,
                             2: peak * 3 // 5, 3: peak,
                             4: peak * 3 // 5, 5: peak // 3,
                             6: peak // 8}.get(phase, 0)
                    self.assertGreaterEqual(value, 0)
                    self.assertLessEqual(value, 100)
                    brightness.add(value)
        self.assertGreater(len(brightness), 30)


if __name__ == "__main__":
    unittest.main()
