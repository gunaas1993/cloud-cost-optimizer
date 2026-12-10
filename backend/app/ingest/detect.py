"""Format detection from the header row or JSON keys (design section 7.2)."""

from collections.abc import Iterable

from app.ingest.columns import AZURE_COST_COLUMNS

BILLING_SOURCE_TYPES = ("aws_cur_legacy", "aws_cur2", "focus", "azure_export")
SOURCE_TYPES = (*BILLING_SOURCE_TYPES, "inventory")


class UnknownFormat(ValueError):
    """No supported format matches the file; `headers` holds what the file has."""

    def __init__(self, headers: list[str]) -> None:
        super().__init__("No supported format matches the file's header row.")
        self.headers = headers


def detect(headers: Iterable[str]) -> str:
    """Return the billing source type for a header row. The first match wins."""
    original = list(headers)
    names = {h.strip().lower() for h in original}
    if "line_item_usage_type" in names:
        return "aws_cur2"
    if "lineitem/usagetype" in names:
        return "aws_cur_legacy"
    if {"billedcost", "chargeperiodstart"} <= names:
        return "focus"
    if "metercategory" in names and names & AZURE_COST_COLUMNS:
        return "azure_export"
    raise UnknownFormat(original)
