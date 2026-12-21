"""Offline contract and privacy tests for first-time XiaoZhi binding."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import uuid

SOURCE = Path(__file__).resolve().parents[1] / "tools" / "xiaozhi_first_bind.py"
spec = importlib.util.spec_from_file_location("xiaozhi_first_bind", SOURCE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FirstBindTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home = Path(self.temp.name)
        for k, v in {
            "HOME": home,
            "IDENTITY": home / "xiaozhi_identity.json",
            "FIRST": home / "xiaozhi_test.json",
            "SECOND": home / "xiaozhi_response.json",
        }.items():
            old = getattr(mod, k)
            setattr(mod, k, v)
            self.addCleanup(setattr, mod, k, old)

    def enroll_identity(self):
        with mock.patch("builtins.input", return_value="02:11:22:33:44:55"):
            with contextlib.redirect_stdout(io.StringIO()):
                mod.init()

    def test_init_creates_private_uuid_v4(self):
        self.enroll_identity()
        ident = mod.identity()
        self.assertEqual(ident["mac"], "02:11:22:33:44:55")
        self.assertEqual(uuid.UUID(ident["uuid"]).version, 4)
        self.assertEqual(mod.IDENTITY.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            mod.init()

    def test_invalid_mac_and_insecure_url(self):
        with self.assertRaises(ValueError):
            mod.device_mac("ff:ff:ff:ff:ff:ff")
        with self.assertRaises(ValueError):
            mod.ota_endpoint("http://api.tenclass.net/xiaozhi/ota/")
        with self.assertRaises(ValueError):
            mod.ota_endpoint("https://example.com:foo/")

    def test_start_displays_only_binding_code(self):
        self.enroll_identity()
        response = {"activation": {"code": "381924", "challenge": "hidden"},
                    "websocket": {"url": "wss://example.test/x", "token": "PRIVATE_TOKEN"}}
        out = io.StringIO()
        with mock.patch.object(mod, "post_json", return_value=(200, response)):
            with contextlib.redirect_stdout(out):
                mod.start(mod.DEFAULT_OTA)
        self.assertIn("BIND_CODE=381924", out.getvalue())
        self.assertNotIn("PRIVATE_TOKEN", out.getvalue())
        self.assertFalse(mod.FIRST.exists())
        self.assertFalse(mod.SECOND.exists())

    def test_finish_writes_exact_two_client_files(self):
        self.enroll_identity()
        payload = {"websocket": {"url": "wss://example.test/x", "token": "SECRET"}}
        with mock.patch.object(mod, "post_json", side_effect=[(200, {}), (200, payload)]):
            with contextlib.redirect_stdout(io.StringIO()):
                mod.finish(mod.DEFAULT_OTA)
        first = json.loads(mod.FIRST.read_text())
        second = json.loads(mod.SECOND.read_text())
        self.assertEqual(first["mac"], "02:11:22:33:44:55")
        self.assertEqual(first["uuid"], mod.identity()["uuid"])
        self.assertEqual(second, payload)
        self.assertEqual(mod.FIRST.stat().st_mode & 0o777, 0o600)
        self.assertEqual(mod.SECOND.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            mod.finish(mod.DEFAULT_OTA)

    def test_pending_does_not_save_credentials(self):
        self.enroll_identity()
        with mock.patch.object(mod, "post_json", return_value=(202, {"message": "pending"})):
            with contextlib.redirect_stdout(io.StringIO()):
                mod.finish(mod.DEFAULT_OTA)
        self.assertFalse(mod.FIRST.exists())
        self.assertFalse(mod.SECOND.exists())

    def test_invalid_token_and_existing_files_refused(self):
        self.enroll_identity()
        with self.assertRaises(ValueError):
            mod.write_credentials(mod.identity(),
                {"websocket": {"url": "ws://localhost", "token": "SECRET"}})
        mod.FIRST.write_text("{}")
        os.chmod(mod.FIRST, 0o600)
        with self.assertRaises(ValueError):
            mod.write_credentials(mod.identity(),
                {"websocket": {"url": "wss://example.test/x", "token": "SECRET"}})

    def test_query_contains_matching_identity(self):
        self.enroll_identity()
        ident = mod.identity()
        head, body = mod.headers(ident), mod.ota_body(ident)
        self.assertEqual(head["Device-Id"], body["mac_address"])
        self.assertEqual(head["Client-Id"], body["uuid"])
        self.assertEqual(head["Activation-Version"], "1")
        self.assertEqual(body["version"], 2)
        self.assertNotIn("flash_size", body)
        self.assertNotIn("chip_model_name", body)


if __name__ == "__main__":
    unittest.main()
