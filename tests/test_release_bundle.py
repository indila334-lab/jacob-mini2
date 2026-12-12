"""Offline regression tests for reboot-safe release manifest validation."""

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "verify_release_bundle.py"
spec = importlib.util.spec_from_file_location("verify_release_bundle", SCRIPT)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "release"
        self.root.mkdir()
        self.manifest = base / "manifest.json"

    def record(self, name="bin/connector", payload=b"synthetic-ARM-fixture"):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        return {
            "path": name,
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }

    def save(self, records):
        self.manifest.write_text(
            json.dumps({"schema": 1, "files": records}), encoding="utf-8"
        )

    def verify(self, budget=100000):
        return module.verify_bundle(self.root, self.manifest, budget)

    def test_valid_release(self):
        a = self.record()
        b = self.record("bin/player", b"pcm-player")
        self.save([a, b])
        self.assertEqual(self.verify(), (2, a["size"] + b["size"]))

    def test_modified_payload_rejected(self):
        a = self.record()
        self.save([a])
        (self.root / a["path"]).write_bytes(b"x" * a["size"])
        with self.assertRaisesRegex(module.BundleError, "SHA256"):
            self.verify()

    def test_missing_payload_rejected(self):
        a = self.record()
        self.save([a])
        (self.root / a["path"]).unlink()
        with self.assertRaises(module.BundleError):
            self.verify()

    def test_size_budget_enforced(self):
        a = self.record()
        self.save([a])
        with self.assertRaisesRegex(module.BundleError, "budget"):
            self.verify(budget=a["size"] - 1)

    def test_parent_traversal_rejected(self):
        a = self.record()
        a["path"] = "../outside"
        self.save([a])
        with self.assertRaisesRegex(module.BundleError, "relative"):
            self.verify()

    def test_absolute_path_rejected(self):
        a = self.record()
        a["path"] = "/etc/shadow"
        self.save([a])
        with self.assertRaises(module.BundleError):
            self.verify()

    def test_symlink_payload_rejected(self):
        a = self.record()
        target = self.root / a["path"]
        target.rename(target.with_suffix(".original"))
        target.symlink_to(target.with_suffix(".original"))
        self.save([a])
        with self.assertRaisesRegex(module.BundleError, "symlink"):
            self.verify()

    def test_symlink_parent_rejected(self):
        a = self.record()
        payload = (self.root / a["path"]).read_bytes()
        (self.root / a["path"]).unlink()
        (self.root / "bin").rmdir()
        external = Path(self.tmp.name) / "other"
        external.mkdir()
        (external / "connector").write_bytes(payload)
        (self.root / "bin").symlink_to(external, target_is_directory=True)
        self.save([a])
        with self.assertRaisesRegex(module.BundleError, "symlink"):
            self.verify()

    def test_duplicate_path_rejected(self):
        a = self.record()
        self.save([a, a])
        with self.assertRaisesRegex(module.BundleError, "duplicate"):
            self.verify()

    def test_empty_manifest_rejected(self):
        self.save([])
        with self.assertRaises(module.BundleError):
            self.verify()

    def test_file_size_mismatch_rejected(self):
        a = self.record()
        a["size"] += 1
        self.save([a])
        with self.assertRaisesRegex(module.BundleError, "size mismatch"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
