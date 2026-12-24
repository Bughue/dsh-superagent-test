from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fx  # noqa: E402


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


class ConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.table = fx.load_rate_table()

    def convert(self, amount: str, currency: str, when: str) -> fx.Conversion:
        return fx.convert(Decimal(amount), currency, at(when), self.table)

    def test_usd_at_shanghai_noon(self) -> None:
        result = self.convert("100", "USD", "2026-12-22T12:00:00+08:00")
        self.assertEqual(result.rate, Decimal("7.1600"))
        self.assertEqual(result.converted, Decimal("716.00"))
        self.assertEqual(result.rate_date.isoformat(), "2026-12-22")

    def test_eur_at_new_york_noon(self) -> None:
        result = self.convert("100", "EUR", "2026-12-22T12:00:00-05:00")
        self.assertEqual(result.rate, Decimal("7.7800"))
        self.assertEqual(result.converted, Decimal("778.00"))

    def test_gbp_late_evening_in_shanghai(self) -> None:
        result = self.convert("50", "GBP", "2026-12-22T22:30:00+08:00")
        self.assertEqual(result.rate, Decimal("9.2600"))
        self.assertEqual(result.converted, Decimal("463.00"))

    def test_jpy_at_early_evening_in_shanghai(self) -> None:
        result = self.convert("10000", "JPY", "2026-12-22T18:00:00+08:00")
        self.assertEqual(result.rate, Decimal("0.0484"))
        self.assertEqual(result.converted, Decimal("484.00"))

    def test_utc_source_uses_previous_utc_day_before_shanghai_dawn(self) -> None:
        result = self.convert("100", "USD", "2026-12-22T01:00:00+08:00")
        self.assertEqual(result.rate_date.isoformat(), "2026-12-21")
        self.assertEqual(result.rate, Decimal("7.1400"))

    def test_utc_source_uses_previous_utc_day_after_shanghai_midnight(self) -> None:
        result = self.convert("100", "USD", "2026-12-23T00:30:00+08:00")
        self.assertEqual(result.rate_date.isoformat(), "2026-12-22")
        self.assertEqual(result.rate, Decimal("7.1600"))

    def test_utc_source_rolls_forward_for_new_york_evening(self) -> None:
        result = self.convert("100", "USD", "2026-12-21T23:00:00-05:00")
        self.assertEqual(result.rate_date.isoformat(), "2026-12-22")
        self.assertEqual(result.rate, Decimal("7.1600"))

    def test_table_timezone_defines_calendar_day(self) -> None:
        table = fx.RateTable(
            base=self.table.base,
            timezone="Asia/Shanghai",
            rates=self.table.rates,
        )
        result = fx.convert(
            Decimal("100"), "USD", at("2026-12-21T17:00:00+00:00"), table
        )
        self.assertEqual(result.rate_date.isoformat(), "2026-12-22")
        self.assertEqual(result.rate, Decimal("7.1600"))

    def test_unknown_rate_timezone_is_rejected(self) -> None:
        table = fx.RateTable(
            base=self.table.base,
            timezone="Not/AZone",
            rates=self.table.rates,
        )
        with self.assertRaises(fx.FxError):
            fx.convert(
                Decimal("100"), "USD", at("2026-12-22T12:00:00+08:00"), table
            )

    def test_each_quoted_day_uses_its_own_row(self) -> None:
        for raw_day, quotes in self.table.rates.items():
            with self.subTest(day=raw_day.isoformat()):
                result = self.convert(
                    "100", "USD", f"{raw_day.isoformat()}T12:00:00+08:00"
                )
                self.assertEqual(result.rate_date, raw_day)
                self.assertEqual(result.rate, quotes["USD"])

    def test_currency_code_is_case_insensitive(self) -> None:
        result = self.convert("100", "usd", "2026-12-22T12:00:00+08:00")
        self.assertEqual(result.currency, "USD")
        self.assertEqual(result.rate, Decimal("7.1600"))

    def test_amount_is_rounded_half_up_to_cents(self) -> None:
        result = self.convert("1.23", "USD", "2026-12-22T12:00:00+08:00")
        self.assertEqual(result.converted, Decimal("8.81"))

    def test_zero_amount(self) -> None:
        result = self.convert("0", "USD", "2026-12-22T12:00:00+08:00")
        self.assertEqual(result.converted, Decimal("0.00"))

    def test_unknown_currency_is_rejected(self) -> None:
        with self.assertRaises(fx.UnknownCurrency):
            self.convert("10", "AUD", "2026-12-22T12:00:00+08:00")

    def test_unavailable_rate_date_is_rejected(self) -> None:
        with self.assertRaises(fx.RateUnavailable):
            self.convert("10", "USD", "2027-01-01T12:00:00+08:00")

    def test_negative_amount_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.convert("-1", "USD", "2026-12-22T12:00:00+08:00")


class CommandLineTests(unittest.TestCase):
    def run_cli(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "fx.py"), *args],
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    def test_cli_prints_plain_result(self) -> None:
        done = self.run_cli(
            "100", "USD", "--at", "2026-12-22T12:00:00+08:00"
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("100.00 USD = 716.00 CNY", done.stdout)
        self.assertIn("2026-12-22", done.stdout)

    def test_cli_json(self) -> None:
        done = self.run_cli(
            "100", "USD", "--at", "2026-12-22T12:00:00+08:00", "--json"
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        payload = json.loads(done.stdout)
        self.assertEqual(payload["rate"], "7.1600")
        self.assertEqual(payload["converted"], "716.00")
        self.assertEqual(payload["rate_date"], "2026-12-22")
        self.assertEqual(payload["rate_timezone"], "UTC")

    def test_cli_reported_repro_returns_full_expected_payload(self) -> None:
        done = self.run_cli(
            "100", "USD", "--at", "2026-12-22T12:00:00+08:00", "--json"
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(
            json.loads(done.stdout),
            {
                "amount": "100.00",
                "currency": "USD",
                "rate": "7.1600",
                "converted": "716.00",
                "base": "CNY",
                "rate_date": "2026-12-22",
                "rate_timezone": "UTC",
            },
        )

    def test_cli_json_crosses_utc_date_boundary(self) -> None:
        done = self.run_cli(
            "100", "USD", "--at", "2026-12-22T01:00:00+08:00", "--json"
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        payload = json.loads(done.stdout)
        self.assertEqual(payload["rate_date"], "2026-12-21")
        self.assertEqual(payload["rate"], "7.1400")
        self.assertEqual(payload["converted"], "714.00")
        self.assertEqual(payload["rate_timezone"], "UTC")

    def test_cli_naive_timestamp_uses_rate_source_date(self) -> None:
        env = dict(os.environ, TZ="Asia/Shanghai")
        done = self.run_cli(
            "100",
            "USD",
            "--at",
            "2026-12-23T00:30:00",
            "--json",
            env=env,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        payload = json.loads(done.stdout)
        self.assertEqual(payload["rate_date"], "2026-12-22")
        self.assertEqual(payload["rate"], "7.1600")

    def test_cli_verbose_logs_selected_date(self) -> None:
        done = self.run_cli(
            "10",
            "USD",
            "--at",
            "2026-12-22T12:00:00+08:00",
            "--verbose",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("rate_date=2026-12-22", done.stderr)

    def test_cli_invalid_currency_fails_cleanly(self) -> None:
        done = self.run_cli(
            "10", "AUD", "--at", "2026-12-22T12:00:00+08:00"
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("AUD is not quoted", done.stderr)


if __name__ == "__main__":
    unittest.main()
