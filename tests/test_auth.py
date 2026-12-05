# -*- coding: utf-8 -*-
import os
import tempfile
import unittest

from gas_cs.auth import AuthService, extract_credentials
from gas_cs.config import Config

try:
    from .fakes import FakeTransport, login_ok, ok, raw
except ImportError:
    from fakes import FakeTransport, login_ok, ok, raw


TOKEN = "0123456789abcdef0123456789abcdef"
CONFIG_DATA = {
    "token": "f" * 32,
    "user_no": "U0001",
    "meter_no": "M0001",
    "mqtt": {"host": "127.0.0.1"},
}


class ExtractTest(unittest.TestCase):
    def test_full_url(self):
        text = "http://cloudselfhelp-mobile.eslink.cc/#/index?token=%s&opid=abcdefghijklmnop" % TOKEN
        token, opid = extract_credentials(text)
        self.assertEqual(token, TOKEN)
        self.assertEqual(opid, "abcdefghijklmnop")

    def test_bare_token(self):
        self.assertEqual(extract_credentials(TOKEN), (TOKEN, ""))

    def test_token_in_har_text(self):
        text = '{"url": "https://x/y?token=%s"}' % TOKEN
        self.assertEqual(extract_credentials(text)[0], TOKEN)

    def test_missing_token(self):
        self.assertEqual(extract_credentials("no credentials here"), ("", ""))

    def test_empty(self):
        self.assertEqual(extract_credentials(None), ("", ""))


class AuthServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "config.json")
        Config.from_dict(CONFIG_DATA).save(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def read(self):
        with open(self.path, encoding="utf-8") as handle:
            return handle.read()

    def test_valid_token_is_saved_with_session(self):
        transport = FakeTransport([login_ok("sess-new"), ok({"money": "8.88"})])
        service = AuthService(self.path, transport=transport)
        result = service.import_credentials("token=%s" % TOKEN)
        self.assertTrue(result["ok"])
        self.assertEqual(result["money"], 8.88)
        config = Config.load(self.path)
        self.assertEqual(config.token, TOKEN)
        self.assertEqual(config.session, "sess-new")

    def test_invalid_token_leaves_config_untouched(self):
        before = self.read()
        transport = FakeTransport([raw(""), raw("")])
        service = AuthService(self.path, transport=transport)
        result = service.import_credentials("token=%s" % TOKEN)
        self.assertFalse(result["ok"])
        self.assertIn("无效", result["error"])
        self.assertEqual(self.read(), before)

    def test_missing_token_rejected_without_network(self):
        transport = FakeTransport([])
        service = AuthService(self.path, transport=transport)
        result = service.import_credentials("just some text")
        self.assertFalse(result["ok"])
        self.assertEqual(transport.calls, [])

    def test_after_import_callback(self):
        calls = []
        transport = FakeTransport([login_ok(), ok({"money": "1.00"})])
        service = AuthService(self.path, transport=transport, after_import=lambda: calls.append(1))
        service.import_credentials("token=%s" % TOKEN)
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
