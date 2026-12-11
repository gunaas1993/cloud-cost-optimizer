"""Small helpers shared by the rules."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from app.ingest.values import parse_date


def parse_number(value: Any) -> float | None:
    """A number from inventory data, or None when it is missing or not a number."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_datetime(value: Any) -> datetime | None:
    """An aware UTC datetime from a datetime or ISO 8601 text, or None when it is not one."""
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return parse_date(str(value))
    except (ValueError, OverflowError):
        return None


def pct(value: float) -> str:
    """A percentage with one decimal, for evidence."""
    return f"{value:.1f}%"


def quantity(value: Decimal) -> str:
    """A billed quantity without trailing zeros, for evidence: 720.000000 becomes 720."""
    return f"{value.normalize():f}"
