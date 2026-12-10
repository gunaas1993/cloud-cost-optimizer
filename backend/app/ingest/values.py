"""Value parsing shared by the billing and inventory parsers (design section 7.1)."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

# Dates outside this range are typos, and they overflow date arithmetic and the database.
MIN_YEAR, MAX_YEAR = 1970, 2100
# cost_line_item.cost and quantity are NUMERIC(18, 6), so they hold less than 10^12.
MAX_NUMBER = Decimal(10) ** 12


def parse_date(value: str) -> datetime:
    """Parse an ISO 8601 date or time, or an Azure `MM/DD/YYYY` date, as an aware UTC datetime.

    A value without a time zone is taken as UTC. Raises ValueError for anything else,
    including years outside 1970 to 2100.
    """
    text = value.strip()
    if "/" in text:
        parsed = datetime.strptime(text, "%m/%d/%Y")  # Azure exports
    else:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if not MIN_YEAR <= parsed.year <= MAX_YEAR:
        raise ValueError(f"year {parsed.year} is outside {MIN_YEAR} to {MAX_YEAR}")
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def parse_decimal(value: Any) -> Decimal:
    """Parse a number from text, an int, or a float as an exact Decimal.

    Raises InvalidOperation for booleans, NaN, infinity, and values of 10^12 or more.
    """
    if isinstance(value, bool):
        raise InvalidOperation
    if isinstance(value, (int, float)):
        value = repr(value)
    number = Decimal(str(value).strip())
    if not number.is_finite() or abs(number) >= MAX_NUMBER:
        raise InvalidOperation
    return number
