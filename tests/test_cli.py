# -*- coding: utf-8 -*-
import unittest
from datetime import date

from gas_cs.cli import build_parser, collect, summary


class FakeClient:
    def __init__(self):
        self.calls = []

    def get_balance(self):
        self.calls.append("balance")
        return 12.5

    def get_total(self, start, end):
        self.calls.append(("total", start, end))
        return 438.0 if start.startswith("2000") else 210.0

    def get_daily(self, month):
        self.calls.append(("daily", month))
        if month == "2026-11":
            return {"2026-11-30": 0.8}
        return {"2026-12-03": 1.2, "2026-12-04": 0.5}


class CollectTest(unittest.TestCase):
    def test_collect_merges_two_months(self):
        client = FakeClient()
        snapshot = collect(client, today=date(2026, 12, 5))
        self.assertEqual(snapshot.balance, 12.5)
        self.assertEqual(snapshot.total, 438.0)
        self.assertEqual(snapshot.year_total, 210.0)
        self.assertEqual(set(snapshot.daily), {"2026-11-30", "2026-12-03", "2026-12-04"})
        self.assertIn(("daily", "2026-11"), client.calls)
        self.assertIn(("daily", "2026-12"), client.calls)

    def test_summary_fields(self):
        client = FakeClient()
        snapshot = collect(client, today=date(2026, 12, 5))
        data = summary(snapshot)
        self.assertEqual(data["last_date"], "2026-12-04")
        self.assertEqual(data["yesterday"], 0.5)
        self.assertEqual(data["days"], 3)


class ParserTest(unittest.TestCase):
    def test_defaults(self):
        args = build_parser().parse_args([])
        self.assertFalse(args.dry_run)
        self.assertIsNone(args.config)

    def test_dry_run_flag(self):
        args = build_parser().parse_args(["--dry-run", "--config", "/tmp/x.json"])
        self.assertTrue(args.dry_run)
        self.assertEqual(args.config, "/tmp/x.json")


if __name__ == "__main__":
    unittest.main()
