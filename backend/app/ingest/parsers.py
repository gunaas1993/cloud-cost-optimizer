"""Billing file parsing (design sections 7.1 and 7.4).

Files are untrusted input: every row is validated, nothing is evaluated as code, and
CSV files are read as a stream so memory use does not grow with file size.
"""

import csv
import gzip
import io
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO, Any

from app.ingest.columns import ALIASES, FOCUS_PROVIDERS, LEGACY_TAG_PREFIX
from app.ingest.detect import UnknownFormat
from app.ingest.keys import resource_key
from app.ingest.records import ChargeType, CostLineItem

GZIP_MAGIC = b"\x1f\x8b"
USAGE_TYPES = {"usage", "discountedusage", "savingsplancoveredusage"}
OTHER_KNOWN = {"credit": "credit", "refund": "refund", "tax": "tax"}

csv.field_size_limit(10 * 1024 * 1024)


class InvalidFile(ValueError):
    """The file cannot be read as UTF-8 CSV or JSON."""


@dataclass(frozen=True)
class RowError:
    row: int
    reason: str


@dataclass
class Upload:
    """An opened upload: either billing rows or an inventory document."""

    headers: list[str]
    rows: Iterator[tuple[int, dict[str, Any]]]
    inventory: dict[str, Any] | None = None


def _open_binary(path: Path) -> IO[bytes]:
    raw = path.open("rb")
    if raw.read(2) == GZIP_MAGIC:
        raw.seek(0)
        return gzip.GzipFile(fileobj=raw, mode="rb")  # type: ignore[return-value]
    raw.seek(0)
    return raw


def _first_char(path: Path) -> str:
    with _open_binary(path) as binary:
        try:
            head = binary.read(4096).decode("utf-8-sig", errors="strict").lstrip()
        except (UnicodeDecodeError, OSError, EOFError) as error:
            raise InvalidFile(f"The file is not UTF-8 text: {error}") from None
    return head[:1]


@contextmanager
def open_upload(path: Path) -> Iterator[Upload]:
    first = _first_char(path)
    if first in ("{", "["):
        yield _open_json(path)
        return
    binary = _open_binary(path)
    text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
    try:
        reader = csv.reader(text)
        try:
            headers = next(reader)
        except StopIteration:
            raise UnknownFormat([]) from None
        headers = [h.strip() for h in headers]
        yield Upload(headers=headers, rows=_csv_rows(reader, headers))
    except (UnicodeDecodeError, csv.Error, OSError, EOFError) as error:
        raise InvalidFile(f"The file cannot be read as CSV: {error}") from None
    finally:
        text.close()


def _csv_rows(reader: Any, headers: list[str]) -> Iterator[tuple[int, dict[str, Any]]]:
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            yield reader.line_num, dict(zip(headers, row, strict=False))
    except (UnicodeDecodeError, csv.Error, OSError, EOFError) as error:
        raise InvalidFile(f"The file cannot be read as CSV: {error}") from None


def _open_json(path: Path) -> Upload:
    try:
        with _open_binary(path) as binary:
            data = json.load(io.TextIOWrapper(binary, encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError, EOFError) as error:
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
    rows = ((index, item) for index, item in enumerate(items, start=1))
    return Upload(headers=headers, rows=rows)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- values


def parse_date(value: str) -> datetime:
    text = value.strip()
    if "/" in text:
        parsed = datetime.strptime(text, "%m/%d/%Y")  # Azure exports
    else:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def parse_decimal(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise InvalidOperation
    if isinstance(value, (int, float)):
        value = repr(value)
    number = Decimal(str(value).strip())
    if not number.is_finite():
        raise InvalidOperation
    return number


def map_charge_type(value: str) -> ChargeType:
    name = value.strip().lower()
    if name in USAGE_TYPES:
        return "usage"
    return OTHER_KNOWN.get(name, "other")  # type: ignore[return-value]


def parse_tags(value: Any) -> dict[str, str]:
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
    return {_tag_key(str(k)): "" if v is None else str(v) for k, v in data.items()}


def _tag_key(key: str) -> str:
    for prefix in ("user:", "user_"):
        if key.startswith(prefix):
            return key[len(prefix) :]
    return key


# --------------------------------------------------------------------------- rows


class _Row:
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
        value = self.get(field_name)
        return None if value is None else str(value).strip() or None


class RowInvalid(ValueError):
    pass


def _required(row: _Row, field_name: str) -> str:
    value = row.text(field_name)
    if value is None:
        raise RowInvalid(f"{field_name} is missing")
    return value


def _date(row: _Row, field_name: str) -> datetime:
    value = _required(row, field_name)
    try:
        return parse_date(value)
    except ValueError:
        raise RowInvalid(f"{field_name} is not a date: {value[:40]!r}") from None


def _number(row: _Row, field_name: str, default: Decimal | None = None) -> Decimal:
    value = row.get(field_name)
    if value is None or value == "":
        if default is not None:
            return default
        raise RowInvalid(f"{field_name} is missing")
    try:
        return parse_decimal(value)
    except (InvalidOperation, ValueError):
        raise RowInvalid(f"{field_name} is not a number: {str(value)[:40]!r}") from None


def parse_row(source_type: str, raw: dict[str, Any]) -> CostLineItem:
    if not isinstance(raw, dict):
        raise RowInvalid("row is not an object")
    row = _Row(raw, ALIASES[source_type])
    if source_type == "focus":
        provider_name = _required(row, "provider")
        provider = FOCUS_PROVIDERS.get(provider_name.lower())
        if provider is None:
            raise RowInvalid(f"unsupported provider: {provider_name[:40]}")
    else:
        provider = "azure" if source_type == "azure_export" else "aws"

    usage_start = _date(row, "usage_start")
    if source_type == "azure_export":
        usage_end = usage_start + timedelta(days=1)
        sub_category = row.text("meter_sub_category") or ""
        meter = row.text("meter_name") or ""
        usage_type = f"{sub_category}/{meter}" if sub_category else meter
    else:
        usage_end = _date(row, "usage_end")
        usage_type = row.text("usage_type") or ""
    if usage_end < usage_start:
        raise RowInvalid("usage_end is before usage_start")

    account_id = _required(row, "account_id")
    cost = _number(row, "cost")
    quantity = _number(row, "quantity", default=Decimal(0))
    currency = _required(row, "currency").upper()
    if currency != "USD":
        raise RowInvalid(f"unsupported currency: {currency[:8]}")

    if source_type == "aws_cur_legacy":
        tags = {
            str(k).strip()[len(LEGACY_TAG_PREFIX) :]: str(v)
            for k, v in raw.items()
            if str(k).strip().lower().startswith(LEGACY_TAG_PREFIX) and v not in (None, "")
        }
    else:
        try:
            tags = parse_tags(row.get("tags"))
        except (ValueError, TypeError):
            raise RowInvalid("tags are not a JSON object") from None

    raw_resource_id = row.text("resource_id")
    region = row.text("region")
    return CostLineItem(
        provider=provider,
        account_id=account_id[:64],
        usage_start=usage_start,
        usage_end=usage_end,
        service=(row.text("service") or "")[:128],
        usage_type=usage_type[:255],
        resource_id=raw_resource_id[:512] if raw_resource_id else None,
        resource_key=(resource_key(raw_resource_id) or "")[:512] or None,
        region=region.lower()[:64] if region else None,
        quantity=quantity,
        unit=(row.text("unit") or None),
        cost=cost,
        currency=currency,
        charge_type=map_charge_type(row.text("charge_type") or ""),
        tags=tags,
    )


def parse_rows(
    source_type: str, rows: Iterator[tuple[int, dict[str, Any]]]
) -> Iterator[CostLineItem | RowError]:
    for number, raw in rows:
        try:
            yield parse_row(source_type, raw)
        except RowInvalid as error:
            yield RowError(row=number, reason=str(error))
