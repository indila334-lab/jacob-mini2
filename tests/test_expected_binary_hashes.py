"""Source-backed inventory constraints; never install, copy or run device payloads."""
import json
import re
import unittest
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "inventory" / "expected_binary_hashes.json"


class BinaryInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def test_manifest_has_four_generations_and_no_deploy_claim(self):
        self.assertEqual(self.data["schema"], 1)
        for version in ("r2", "r3", "r4diag", "r5"):
            self.assertIn(version, self.data)
            self.assertGreater(len(self.data[version]["components"]), 0)
        self.assertIn("inventory", self.data["scope"])

    def test_all_expected_digests_are_complete_lowercase_sha256(self):
        for version in ("r2", "r3", "r4diag", "r5"):
            for component in self.data[version]["components"]:
                with self.subTest(version=version, component=component["name"]):
                    self.assertRegex(component["sha256"], r"^[0-9a-f]{64}$")
                    self.assertIn("evidence", component)

    def test_r2_r3_share_exactly_three_of_four_components(self):
        old = {x["name"]: x["sha256"] for x in self.data["r2"]["components"]}
        new = {x["name"]: x["sha256"] for x in self.data["r3"]["components"]}
        self.assertEqual(set(old), set(new))
        different = [name for name in old if old[name] != new[name]]
        self.assertEqual(different, ["jacob-auto-connector-arm"])

    def test_r4diag_is_explicitly_partial_not_deployable(self):
        self.assertEqual(len(self.data["r4diag"]["components"]), 3)
        self.assertTrue(self.data["r4diag"]["unverified"])
        self.assertTrue(any("ALSA" in x for x in self.data["r4diag"]["unverified"]))

    def test_r5_variants_differ_and_status_marks_eof(self):
        parts = self.data["r5"]["components"]
        self.assertEqual(len(parts), 2)
        self.assertNotEqual(parts[0]["sha256"], parts[1]["sha256"])
        self.assertIn("EOF", self.data["r5"]["status"])


if __name__ == "__main__":
    unittest.main()
