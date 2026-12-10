"""Small helpers shared by the rules."""

from datetime import datetime
from typing import Any

from app.ingest.parsers import parse_date


def number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def date(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value:
        return None
    try:
        return parse_date(str(value))
    except ValueError:
        return None


def pct(value: float) -> str:
    return f"{value:.1f}%"


def days_between(earlier: datetime, later: datetime) -> int:
    return int((later - earlier).total_seconds() // 86400)
