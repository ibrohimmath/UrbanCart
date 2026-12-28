"""T3: parse the POS values. Every function raises ValueError for a value it can't accept."""

from __future__ import annotations

import re
import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

LOCAL_TIMEZONE = "Asia/Tashkent"


def parse_sold_at(text: str) -> dt.datetime:
    """'2026-12-05 14:40:47', '05.12.2026 14:40:47' (Tashkent), '2026-12-05T09:40:47Z',
    '2026-12-05T14:40:47+05:00'  ->  timezone-aware datetime in Asia/Tashkent."""
    # print(text)
    FORMATS = (
        ("%Y-%m-%d %H:%M:%S", True),
        ("%d.%m.%Y %H:%M:%S", True),
        ("%Y-%m-%dT%H:%M:%S%z", False),
    )
    for format_string, isLocal in FORMATS:
        try:
            dtime = dt.datetime.strptime(text, format_string)
            if isLocal:
                dtime = dtime.replace(tzinfo=ZoneInfo(LOCAL_TIMEZONE))
            else:
                dtime = dtime.astimezone(ZoneInfo(LOCAL_TIMEZONE))
            # print(dtime)
            return dtime
        except Exception:
            continue
    raise ValueError


def business_date_of(ts: dt.datetime) -> dt.date:
    """The business day of a timestamp: it runs from 04:00 to 03:59:59 next day, Tashkent time."""
    # ts.astimezone(ZoneInfo(LOCAL_TIMEZONE))
    ts_local = ts.astimezone(ZoneInfo(LOCAL_TIMEZONE))
    ts_local = ts_local - dt.timedelta(hours=4)
    return ts_local.date()


def parse_decimal(text: str) -> Decimal:
    """'12500' -> 12500, '0,848' -> 0.848, '-2' -> -2. Anything else -> ValueError."""
    # print(text)
    if re.match(r"^-?\d+$", text):
        return Decimal(text)
    if re.match(r"^-?\d+[.,]\d+$", text):
        text = text.replace(",", ".")
        parsed_val = Decimal(text)
        return parsed_val
    raise ValueError


def parse_int(text: str) -> int:
    if re.match(r"^-?\d+$", text):
        return int(text)
    raise ValueError


def parse_qty(text: str, unit: str) -> Decimal:
    """Not 0; a whole number when unit == 'pcs'. Negative = refund."""
    try:
        if unit == "pcs":
            if not text.endswith("pcs"):
                raise ValueError

            amount = int(text[:-3])
            if amount == 0:
                raise ValueError
            # print(amount)
            return Decimal(amount)

        elif unit == "kg":
            if not text.endswith("kg"):
                raise ValueError

            amount = parse_decimal(text[:-2])
            if amount == Decimal("0"):
                return ValueError
            # print(amount)
            return amount

        raise ValueError
    except Exception:
        raise ValueError


def parse_price(text: str) -> Decimal:
    """Greater than 0."""
    try:
        amount = parse_decimal(text)
        if amount <= 0:
            raise ValueError
        # print(amount)
        return amount
    except Exception:
        raise ValueError


def parse_discount(text: str) -> Decimal:
    """'' -> 0, '0.15' / '0,15' / '15%' -> 0.15. Must be >= 0 and < 1."""
    if text == "":
        amount = Decimal("0")
        # print(amount)
        return amount
    try:
        if text.endswith("%"):
            text = text[:-1]
            amount = parse_decimal(text)
            amount /= 100
        else:
            amount = parse_decimal(text)
        if amount < 0 or amount >= 1:
            raise ValueError
        # print(amount)
        return amount
    except Exception:
        raise ValueError


def normalise_sku(sku: str) -> str:
    return sku.replace(" ", "").upper()
