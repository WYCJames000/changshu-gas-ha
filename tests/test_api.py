# -*- coding: utf-8 -*-
import unittest

from gas_cs.api import (
    BALANCE_PATH,
    LOGIN_PATH,
    TOTAL_PATH,
    ApiError,
    AuthError,
    EslinkClient,
    IpBlockedError,
    as_float,
    extract_session,
)
from gas_cs.config import Config

try:
    from .fakes import FakeTransport, login_ok, ok, raw
except ImportError:  # python -m unittest discover -s tests
    from fakes import FakeTransport, login_ok, ok, raw


TOKEN = "0123456789abcdef0123456789abcdef"


def make_config(**overrides):
    data = {
        "token": TOKEN,
        "user_no": "U0001",
        "meter_no": "M0001",
        "mqtt": {"host": "127.0.0.1"},
    }
    data.update(overrides)
    return Config.from_dict(data)


class EslinkClientTest(unittest.TestCase):
    def test_balance_logs_in_then_uses_session(self):
        transport = FakeTransport([login_ok("sess-1"), ok({"money": "12.34"})])
        config = make_config()
        client = EslinkClient(config, transport=transport)
        self.assertEqual(client.get_balance(), 12.34)
        self.assertEqual(transport.calls[0]["path"], LOGIN_PATH)
        self.assertEqual(transport.calls[0]["headers"].get("token"), TOKEN)
        self.assertEqual(transport.calls[1]["path"], BALANCE_PATH)
        self.assertEqual(transport.calls[1]["headers"].get("Cookie"), "SESSION=sess-1")
        self.assertEqual(config.session, "sess-1")

    def test_existing_session_skips_login(self):
        transport = FakeTransport([ok({"money": "1.00"})])
        config = make_config(session="sess-2")
        client = EslinkClient(config, transport=transport)
        self.assertEqual(client.get_balance(), 1.0)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(transport.calls[0]["headers"].get("Cookie"), "SESSION=sess-2")

    def test_session_expiry_falls_back_to_token(self):
        transport = FakeTransport([raw(""), ok({"money": "2.50"})])
        config = make_config(session="stale")
        client = EslinkClient(config, transport=transport)
        self.assertEqual(client.get_balance(), 2.5)
        self.assertEqual(transport.calls[1]["headers"].get("token"), TOKEN)
        self.assertNotIn("Cookie", transport.calls[1]["headers"])

    def test_token_expiry_relogs_once(self):
        transport = FakeTransport([
            raw(""),            # 会话失效
            raw(""),            # token 也失效
            login_ok("sess-3"), # 重新兑换
            ok({"money": "3.00"}),
        ])
        config = make_config(session="stale")
        client = EslinkClient(config, transport=transport)
        self.assertEqual(client.get_balance(), 3.0)
        self.assertEqual(config.session, "sess-3")

    def test_403_is_reported_without_retry(self):
        transport = FakeTransport([raw("policy_default_denied", status=403)])
        config = make_config(session="s")
        client = EslinkClient(config, transport=transport)
        with self.assertRaises(IpBlockedError) as ctx:
            client.get_balance()
        self.assertIn("403", str(ctx.exception))
        # 被 IP 拦截时不该再打一次接口
        self.assertEqual(len(transport.calls), 1)

    def test_error_code_raises_api_error(self):
        transport = FakeTransport([raw('{"responseCode":"900000","responseMessage":"token 无效"}')])
        config = make_config(session="s")
        client = EslinkClient(config, transport=transport)
        with self.assertRaises(ApiError):
            client.get_balance()

    def test_non_json_raises_api_error(self):
        transport = FakeTransport([raw("<html>login</html>")])
        client = EslinkClient(make_config(session="s"), transport=transport)
        with self.assertRaises(ApiError):
            client.get_balance()

    def test_total_uses_meter_no_as_user_no(self):
        transport = FakeTransport([ok({"totalGas": "438.0"})])
        client = EslinkClient(make_config(session="s"), transport=transport)
        self.assertEqual(client.get_total("2000-01-01", "2026-12-05"), 438.0)
        params = transport.calls[0]["params"]
        self.assertEqual(params["userNo"], "M0001")
        self.assertEqual(params["start"], "2000-01-01 00:00:00")
        self.assertEqual(params["end"], "2026-12-05 23:59:59")

    def test_daily_parsing_skips_bad_rows(self):
        transport = FakeTransport([ok({"usageDetail": [
            {"readingTime": "2026-12-01 00:00:00", "cycleTotalVolume": "1.2"},
            {"readingTime": "2026-12", "cycleTotalVolume": "9"},
            {"readingTime": "", "cycleTotalVolume": "3"},
            {"readingTime": "2026-12-02", "cycleTotalVolume": None},
        ]})])
        client = EslinkClient(make_config(session="s"), transport=transport)
        self.assertEqual(client.get_daily("2026-12"), {"2026-12-01": 1.2, "2026-12-02": 0.0})

    def test_monthly_parsing(self):
        transport = FakeTransport([ok({"usageDetail": [
            {"readingTime": "2026-01", "cycleTotalVolume": "10"},
            {"readingTime": "2026-02", "cycleTotalVolume": "12.5"},
        ]})])
        client = EslinkClient(make_config(session="s"), transport=transport)
        self.assertEqual(client.get_monthly("2026"), {"2026-01": 10.0, "2026-02": 12.5})

    def test_session_callback_is_invoked(self):
        seen = []
        transport = FakeTransport([login_ok("sess-9"), ok({"money": "5"})])
        client = EslinkClient(make_config(), transport=transport, on_session_change=seen.append)
        client.get_balance()
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].session, "sess-9")

    def test_login_failure_raises_auth_error(self):
        transport = FakeTransport([raw("token 无效", cookies=[], status=200)])
        client = EslinkClient(make_config(), transport=transport)
        with self.assertRaises(AuthError):
            client.get_balance()

    def test_no_credentials_raises(self):
        config = make_config()
        config.token = ""
        client = EslinkClient(config, transport=FakeTransport([]))
        with self.assertRaises(AuthError):
            client.get_balance()


class HelperTest(unittest.TestCase):
    def test_as_float(self):
        self.assertEqual(as_float("1.5"), 1.5)
        self.assertEqual(as_float(None), 0.0)
        self.assertEqual(as_float("x", 7), 7)

    def test_extract_session(self):
        cookies = ["foo=1; Path=/", "SESSION=abc123; Path=/; HttpOnly"]
        self.assertEqual(extract_session(cookies), "abc123")
        self.assertIsNone(extract_session(["a=b"]))


if __name__ == "__main__":
    unittest.main()
