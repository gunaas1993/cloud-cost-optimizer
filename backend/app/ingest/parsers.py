"""Billing file parsing (design sections 7.1 and 7.4).

Files are untrusted input: every row is validated, nothing is evaluated as code, and
CSV files are read as a stream so memory use does not grow with file size. A gzip file
may unpack to at most `max_bytes`, so a small upload cannot expand without limit.
"""

import codecs
import csv
import gzip
import io
import json
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, Any, NoReturn

from app.ingest.columns import ALIASES, FOCUS_PROVIDERS, LEGACY_TAG_PREFIX
from app.ingest.detect import UnknownFormat
from app.ingest.keys import resource_key
from app.ingest.records import ChargeType, CostLineItem, Provider, RowError
from app.ingest.values import parse_date, parse_decimal

GZIP_MAGIC = b"\x1f\x8b"
DEFAULT_MAX_BYTES = 1024 * 1024 * 1024  # the default of CCO_MAX_UNCOMPRESSED_MB
USAGE_TYPES = {"usage", "discountedusage", "savingsplancoveredusage"}
OTHER_KNOWN = {"credit": "credit", "refund": "refund", "tax": "tax"}
# Errors that mean the bytes cannot be read: bad encoding, bad CSV, or a corrupt gzip stream.
READ_ERRORS = (UnicodeDecodeError, csv.Error, OSError, EOFError, zlib.error)
# Maximum lengths of the text columns in cost_line_item (design 6.1).
TEXT_LIMITS = {
    "account_id": 64,
    "service": 128,
    "usage_type": 255,
    "resource_id": 512,
    "region": 64,
    "unit": 64,
}

csv.field_size_limit(10 * 1024 * 1024)


class InvalidFile(ValueError):
    """The file cannot be read as UTF-8 CSV or JSON."""


class FileTooLarge(Exception):
    """The file unpacks to more than the allowed number of bytes."""

    def __init__(self, max_bytes: int) -> None:
        super().__init__(f"The file unpacks to more than {max_bytes // (1024 * 1024)} MB.")
        self.max_bytes = max_bytes


@dataclass
class Upload:
    """An opened upload: either billing rows or an inventory document."""

    headers: list[str]
    rows: Iterator[tuple[int, dict[str, Any]]]
    inventory: dict[str, Any] | None = None


class _Limited(io.RawIOBase):
    """A reader that raises FileTooLarge once more than `limit` bytes have been read."""

    def __init__(self, inner: IO[bytes], limit: int) -> None:
        self.inner = inner
        self.limit = limit
        self.count = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        count = self.inner.readinto(buffer)
        self.count += count
        if self.count > self.limit:
            raise FileTooLarge(self.limit)
        return count

    def close(self) -> None:
        self.inner.close()
        super().close()


def _open_binary(path: Path, max_bytes: int) -> IO[bytes]:
    with path.open("rb") as probe:
        is_gzip = probe.read(2) == GZIP_MAGIC
    if not is_gzip:
        return path.open("rb")
    return io.BufferedReader(_Limited(gzip.open(path, "rb"), max_bytes))


def _first_char(path: Path, max_bytes: int) -> str:
    """The first character after a byte order mark and white space, or "" for an empty file."""
    try:
        with _open_binary(path, max_bytes) as binary:
            head = binary.read(4096)
    except READ_ERRORS as error:
        raise InvalidFile(f"The file cannot be read: {error}") from None
    head = head.removeprefix(codecs.BOM_UTF8).lstrip()
    return chr(head[0]) if head else ""


@contextmanager
def open_upload(path: Path, max_bytes: int = DEFAULT_MAX_BYTES) -> Iterator[Upload]:
    """Open a saved upload as JSON (inventory or billing items) or as a CSV stream.

    CSV rows are read lazily while the context is open. Raises InvalidFile when the bytes
    cannot be read, UnknownFormat when a CSV file has no header row, and FileTooLarge when
    a gzip file unpacks to more than `max_bytes`.
    """
    if _first_char(path, max_bytes) in ("{", "["):
        yield _open_json(path, max_bytes)
        return
    text = io.TextIOWrapper(_open_binary(path, max_bytes), encoding="utf-8-sig", newline="")
    try:
        reader = csv.reader(text)
        try:
            headers = next(reader, None)
        except READ_ERRORS as error:
            raise InvalidFile(f"The file cannot be read as CSV: {error}") from None
        if headers is None:
            raise UnknownFormat([])
        headers = [h.strip() for h in headers]
        yield Upload(headers=headers, rows=_csv_rows(reader, headers))
    finally:
        text.close()


def _csv_rows(reader: Any, headers: list[str]) -> Iterator[tuple[int, dict[str, Any]]]:
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            yield reader.line_num, dict(zip(headers, row, strict=False))
    except READ_ERRORS as error:
        raise InvalidFile(f"The file cannot be read as CSV: {error}") from None


def _reject_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not allowed in JSON")


def _open_json(path: Path, max_bytes: int) -> Upload:
    try:
        with _open_binary(path, max_bytes) as binary:
            text = io.TextIOWrapper(binary, encoding="utf-8-sig")
            data = json.load(text, parse_constant=_reject_constant)
    except (*READ_ERRORS, ValueError, RecursionError) as error:
        # json.JSONDecodeError is a ValueError. RecursionError means absurdly deep nesting.
        raise InvalidFile(f"The file is not valid JSON: {error}") from None
    if isinstance(data, dict) and "schema_version" in data and "resources" in data:
        return Upload(headers=list(data), rows=iter(()), inventory=data)
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    elif isinstance(data, list):
        items = data
    else:
        raise UnknownFormat(list(data) if isinstance(data, dict) else [])
    objects = [item for item in items if isinstance(item, dict)]
    headers = list(objects[0]) if objects else []
    return Upload(headers=headers, rows=enumerate(items, start=1))


# --------------------------------------------------------------------------- values


def map_charge_type(value: str) -> ChargeType:
    """Map a provider's charge type to usage, credit, refund, tax, or other (design 7.1)."""
    name = value.strip().lower()
    if name in USAGE_TYPES:
        return "usage"
    return OTHER_KNOWN.get(name, "other")  # type: ignore[return-value]


def parse_tags(value: Any, strip_user_prefix: bool = False) -> dict[str, str]:
    """Parse a tag map from a dict, a JSON object, or Azure's `"k": "v"` pairs.

    CUR 2.0 writes user tags as `user_team`; with `strip_user_prefix` the key becomes `team`.
    Raises ValueError when the value is not a JSON object.
    """
    if value in (None, ""):
        return {}
    if isinstance(value, dict):
        data = value
    else:
        text = str(value).strip()
        if not text.startswith("{"):
            text = "{" + text + "}"  # Azure writes `"k": "v"` pairs without braces
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("tags must be a JSON object")
    return {
        (_tag_key(str(k)) if strip_user_prefix else str(k)): "" if v is None else str(v)
        for k, v in data.items()
    }


def _tag_key(key: str) -> str:
    for prefix in ("user:", "user_"):
        if key.startswith(prefix):
            return key[len(prefix) :]
    return key


# --------------------------------------------------------------------------- rows


class RowInvalid(ValueError):
    """One billing row breaks a rule; the message is the reason shown to the user."""


class _Row:
    """Case-insensitive access to a raw row through the format's column aliases."""

    def __init__(self, row: dict[str, Any], aliases: dict[str, list[str]]) -> None:
        self.raw = row
        self.lower = {str(k).strip().lower(): v for k, v in row.items()}
        self.aliases = aliases

    def get(self, field_name: str) -> Any:
        for alias in self.aliases.get(field_name, []):
            value = self.lower.get(alias.lower())
            if value is not None and value != "":
                return value
        return None

    def text(self, field_name: str) -> str | None:
        """The field as stripped text, or None. Rejects text longer than its column."""
        value = self.get(field_name)
        text = None if value is None else str(value).strip() or None
        limit = TEXT_LIMITS.get(field_name)
        if text is not None and limit is not None and len(text) > limit:
            raise RowInvalid(f"{field_name} is longer than {limit} characters")
        return text

    def required(self, field_name: str) -> str:
        value = self.text(field_name)
        if value is None:
            raise RowInvalid(f"{field_name} is missing")
        return value

    def date(self, field_name: str) -> datetime:
        value = self.required(field_name)
        try:
            return parse_date(value)
        except (ValueError, OverflowError):
            raise RowInvalid(f"{field_name} is not a date: {value[:40]!r}") from None

    def number(self, field_name: str, default: Decimal | None = None) -> Decimal:
        value = self.get(field_name)
        if value is None:
            if default is not None:
                return default
            raise RowInvalid(f"{field_name} is missing")
        try:
            return parse_decimal(value)
        except (InvalidOperation, ValueError):
            raise RowInvalid(f"{field_name} is not a number: {str(value)[:40]!r}") from None


def _provider(row: _Row, source_type: str) -> Provider:
    if source_type != "focus":
        return "azure" if source_type == "azure_export" else "aws"
    name = row.required("provider")
    provider = FOCUS_PROVIDERS.get(name.lower())
    if provider is None:
        raise RowInvalid(f"unsupported provider: {name[:40]}")
    return provider  # type: ignore[return-value]


def _period_and_usage_type(row: _Row, source_type: str) -> tuple[datetime, datetime, str]:
    """Usage start, usage end, and usage type. Azure rows are one day and name a meter."""
    usage_start = row.date("usage_start")
    if source_type == "azure_export":
        usage_end = usage_start + timedelta(days=1)
        sub_category = row.text("meter_sub_category") or ""
        meter = row.text("meter_name") or ""
        usage_type = f"{sub_category}/{meter}" if sub_category else meter
        if len(usage_type) > TEXT_LIMITS["usage_type"]:
            raise RowInvalid(f"usage_type is longer than {TEXT_LIMITS['usage_type']} characters")
    else:
        usage_end = row.date("usage_end")
        usage_type = row.text("usage_type") or ""
    if usage_end < usage_start:
        raise RowInvalid("usage_end is before usage_start")
    return usage_start, usage_end, usage_type


def _tags(row: _Row, source_type: str) -> dict[str, str]:
    if source_type == "aws_cur_legacy":
        # Each tag is its own `resourceTags/user:<key>` column.
        return {
            str(k).strip()[len(LEGACY_TAG_PREFIX) :]: str(v)
            for k, v in row.raw.items()
            if str(k).strip().lower().startswith(LEGACY_TAG_PREFIX) and v not in (None, "")
        }
    try:
        return parse_tags(row.get("tags"), strip_user_prefix=source_type == "aws_cur2")
    except (ValueError, TypeError):
        raise RowInvalid("tags are not a JSON object") from None


def parse_row(source_type: str, raw: dict[str, Any]) -> CostLineItem:
    """Validate and normalize one billing row. Raises RowInvalid with the reason."""
    if not isinstance(raw, dict):
        raise RowInvalid("row is not an object")
    row = _Row(raw, ALIASES[source_type])
    provider = _provider(row, source_type)
    usage_start, usage_end, usage_type = _period_and_usage_type(row, source_type)
    account_id = row.required("account_id")
    cost = row.number("cost")
    quantity = row.number("quantity", default=Decimal(0))
    currency = row.required("currency").upper()
    if currency != "USD":
        raise RowInvalid(f"unsupported currency: {currency[:8]}")
    raw_resource_id = row.text("resource_id")
    region = row.text("region")
    return CostLineItem(
        provider=provider,
        account_id=account_id,
        usage_start=usage_start,
        usage_end=usage_end,
        service=row.text("service") or "",
        usage_type=usage_type,
        resource_id=raw_resource_id,
        resource_key=resource_key(raw_resource_id),
        region=region.lower() if region else None,
        quantity=quantity,
        unit=row.text("unit"),
        cost=cost,
        currency=currency,
        charge_type=map_charge_type(row.text("charge_type") or ""),
        tags=_tags(row, source_type),
    )


def parse_rows(
    source_type: str, rows: Iterator[tuple[int, dict[str, Any]]]
) -> Iterator[CostLineItem | RowError]:
    """Parse rows lazily, yielding a CostLineItem for each valid row and a RowError otherwise."""
    for number, raw in rows:
        try:
            yield parse_row(source_type, raw)
        except RowInvalid as error:
            yield RowError(row=number, reason=str(error))
