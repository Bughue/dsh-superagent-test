#!/usr/bin/env python3
"""Convert foreign-currency amounts with daily CNY reference rates."""

from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_DATA_FILE = Path(__file__).resolve().parent / "data" / "rates.json"
CENT = Decimal("0.01")
LOGGER = logging.getLogger("fx")


class FxError(Exception):
    """Base class for user-facing conversion errors."""


class UnknownCurrency(FxError):
    """The rate table does not quote this currency."""


class RateUnavailable(FxError):
    """No rate exists for the selected rate date."""


@dataclass(frozen=True)
class RateTable:
    base: str
    timezone: str
    rates: dict[date, dict[str, Decimal]]


@dataclass(frozen=True)
class Conversion:
    amount: Decimal
    currency: str
    rate: Decimal
    converted: Decimal
    base: str
    rate_date: date
    timezone: str

    def as_dict(self) -> dict[str, str]:
        return {
            "amount": str(self.amount.quantize(CENT, rounding=ROUND_HALF_UP)),
            "currency": self.currency,
            "rate": str(self.rate),
            "converted": str(self.converted),
            "base": self.base,
            "rate_date": self.rate_date.isoformat(),
            "rate_timezone": self.timezone,
        }


def load_rate_table(path: Path | str = DEFAULT_DATA_FILE) -> RateTable:
    """Read daily rates from a JSON file."""
    payload = json.loads(
        Path(path).read_text(encoding="utf-8"), parse_float=Decimal
    )
    rates: dict[date, dict[str, Decimal]] = {}
    for raw_date, quotes in payload["rates"].items():
        rates[date.fromisoformat(raw_date)] = {
            code.upper(): Decimal(str(value)) for code, value in quotes.items()
        }
    return RateTable(
        base=str(payload["base_currency"]).upper(),
        timezone=str(payload["rate_timezone"]),
        rates=rates,
    )


def _rate_timezone(name: str) -> ZoneInfo:
    """Resolve the IANA timezone that defines the rate feed's calendar days."""
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise FxError(f"unknown rate source timezone: {name!r}") from exc


def rate_date_for(when: datetime, timezone: str = "UTC") -> date:
    """Return the rate-feed calendar date in ``timezone`` at ``when``.

    ``timezone`` defaults to UTC to match the bundled rate feed.
    """
    if when.tzinfo is None:
        when = when.astimezone()
    return when.astimezone(_rate_timezone(timezone)).date()


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp; a naive value is interpreted as local time."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        when = when.astimezone()
    return when


def convert(
    amount: Decimal | str,
    currency: str,
    when: datetime | None = None,
    table: RateTable | None = None,
) -> Conversion:
    """Convert ``amount`` of ``currency`` to the table's base currency."""
    try:
        amount_decimal = Decimal(amount) if not isinstance(amount, Decimal) else amount
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount: {amount!r}") from exc
    if not amount_decimal.is_finite() or amount_decimal < 0:
        raise ValueError("amount must be a finite, non-negative number")

    if table is None:
        table = load_rate_table()
    if when is None:
        when = datetime.now().astimezone()
    elif when.tzinfo is None:
        when = when.astimezone()

    code = currency.strip().upper()
    rate_date = rate_date_for(when, table.timezone)
    quotes = table.rates.get(rate_date)
    if quotes is None:
        available = ", ".join(day.isoformat() for day in sorted(table.rates))
        raise RateUnavailable(
            f"no rate for {rate_date.isoformat()} "
            f"(source timezone {table.timezone}); available: {available}"
        )
    if code not in quotes:
        raise UnknownCurrency(
            f"{code} is not quoted for {rate_date.isoformat()}; "
            f"available: {', '.join(sorted(quotes))}"
        )

    rate = quotes[code]
    converted = (amount_decimal * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    LOGGER.info(
        "rate_date=%s source_timezone=%s currency=%s rate=%s",
        rate_date.isoformat(),
        table.timezone,
        code,
        rate,
    )
    return Conversion(
        amount=amount_decimal,
        currency=code,
        rate=rate,
        converted=converted,
        base=table.base,
        rate_date=rate_date,
        timezone=table.timezone,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert a foreign-currency amount to CNY using daily rates."
    )
    parser.add_argument("amount", type=Decimal, help="amount to convert")
    parser.add_argument("currency", help="three-letter currency code, e.g. USD")
    parser.add_argument(
        "--at",
        metavar="ISO8601",
        help="timestamp to price at; defaults to the current server time",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=DEFAULT_DATA_FILE,
        help="path to the daily rate table JSON",
    )
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="log the selected rate date"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.verbose:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        when = parse_timestamp(args.at) if args.at else None
        conversion = convert(
            args.amount, args.currency, when=when, table=load_rate_table(args.data)
        )
    except (FxError, ValueError) as exc:
        parser.exit(2, f"fx.py: error: {exc}\n")

    if args.json:
        print(json.dumps(conversion.as_dict(), ensure_ascii=False))
    else:
        print(
            f"{conversion.amount.quantize(CENT, rounding=ROUND_HALF_UP)} "
            f"{conversion.currency} = {conversion.converted} {conversion.base} "
            f"(rate date {conversion.rate_date.isoformat()})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
