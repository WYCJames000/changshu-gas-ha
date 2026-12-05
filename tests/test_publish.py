# -*- coding: utf-8 -*-
import json
import os
import tempfile
import unittest
from datetime import date, datetime

from gas_cs.publish import (
    Snapshot,
    all_messages,
    build_snapshot,
    load_cache,
    month_bounds,
    offline_messages,
    save_cache,
    state_messages,
)


TODAY = date(2026, 12, 5)


def sample_snapshot():
    return build_snapshot(
        balance=12.5,
        total=438.0,
        year_total=210.25,
        daily={"2026-11-30": 0.8, "2026-12-03": 1.2, "2026-12-04": 0.5, "2026-12-05": 9.9},
        now=datetime(2026, 12, 5, 21, 30, 0),
    )


class SnapshotTest(unittest.TestCase):
    def test_yesterday_skips_today(self):
        snapshot = sample_snapshot()
        self.assertEqual(snapshot.yesterday(TODAY), ("2026-12-04", 0.5))

    def test_month_used_only_current_month(self):
        # 本月口径 = 该月已结算日之和，包含今天已结算的部分
        self.assertEqual(sample_snapshot().month_used("2026-12"), 11.6)

    def test_no_history_returns_none(self):
        snapshot = build_snapshot(0, 0, 0, {}, now=datetime(2026, 12, 5))
        self.assertEqual(snapshot.yesterday(TODAY), (None, 0.0))

    def test_history_limit(self):
        daily = {"2026-01-%02d" % day: 1.0 for day in range(1, 29)}
        snapshot = build_snapshot(0, 0, 0, daily, now=datetime(2026, 12, 5))
        self.assertEqual(len(snapshot.history(10)), 10)

    def test_rounding(self):
        snapshot = build_snapshot(1.239, 2.999, 3.111, {"2026-12-04": 0.12345}, now=datetime(2026, 12, 5))
        self.assertEqual(snapshot.balance, 1.24)
        self.assertEqual(snapshot.total, 3.0)
        self.assertEqual(snapshot.daily["2026-12-04"], 0.123)


class MessagesTest(unittest.TestCase):
    def test_state_messages_payloads(self):
        messages = state_messages(sample_snapshot(), today=TODAY, last_ok="2026-12-05 21:30:00")
        payloads = {topic: payload for topic, payload, _ in messages}
        self.assertEqual(payloads["gas_cs/status"], "online")
        self.assertEqual(payloads["gas_cs/balance/state"], "12.50")
        self.assertEqual(payloads["gas_cs/yesterday/state"], "0.50")
        self.assertEqual(payloads["gas_cs/month/state"], "11.60")
        self.assertEqual(payloads["gas_cs/total/state"], "438.00")
        attributes = json.loads(payloads["gas_cs/yesterday/attrs"])
        self.assertEqual(attributes["last_date"], "2026-12-04")
        self.assertFalse(attributes["stale"])
        self.assertEqual(attributes["year_total"], 210.25)

    def test_stale_flag(self):
        messages = state_messages(sample_snapshot(), today=TODAY, stale=True)
        payloads = {topic: payload for topic, payload, _ in messages}
        self.assertTrue(json.loads(payloads["gas_cs/yesterday/attrs"])["stale"])

    def test_all_messages_includes_discovery(self):
        messages = all_messages(sample_snapshot(), today=TODAY)
        topics = [topic for topic, _, _ in messages]
        self.assertEqual(len(topics), 10)
        self.assertEqual(len(topics), len(set(topics)))

    def test_offline_message(self):
        self.assertEqual(offline_messages(), [("gas_cs/status", "offline", True)])

    def test_month_bounds(self):
        self.assertEqual(month_bounds(TODAY), ("2026-12", "2026-11"))
        self.assertEqual(month_bounds(date(2026, 1, 3)), ("2026-01", "2025-12"))


class CacheTest(unittest.TestCase):
    def test_roundtrip(self):
        snapshot = sample_snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cache", "last_good.json")
            save_cache(path, snapshot)
            loaded = load_cache(path)
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded.total, snapshot.total)
            self.assertEqual(loaded.daily, snapshot.daily)

    def test_missing_cache(self):
        self.assertIsNone(load_cache("/nonexistent/last_good.json"))

    def test_corrupt_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "last_good.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            self.assertIsNone(load_cache(path))

    def test_wrong_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "last_good.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"version": 999, "snapshot": {}}, handle)
            self.assertIsNone(load_cache(path))


if __name__ == "__main__":
    unittest.main()
