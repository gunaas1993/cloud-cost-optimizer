"""CCO inventory JSON format, version 1.0 (design section 6.3, docs/inventory-format.md)."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.ingest.keys import resource_key
from app.ingest.parsers import RowError, parse_date
from app.ingest.records import ResourceRecord

RESOURCE_TYPES = {
    "aws": {
        "ebs_volume",
        "elastic_ip",
        "ec2_instance",
        "ebs_snapshot",
        "ami",
        "load_balancer",
        "nat_gateway",
    },
    "azure": {"azure_disk", "azure_public_ip", "azure_vm", "azure_snapshot"},
}


class InvalidInventory(ValueError):
    def __init__(self, messages: list[str]) -> None:
        super().__init__("; ".join(messages))
        self.messages = messages


@dataclass
class InventoryResult:
    provider: str
    account_id: str
    collected_at: datetime | None
    records: list[ResourceRecord] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


def _optional_text(item: dict[str, Any], name: str, limit: int = 512) -> str | None:
    value = item.get(name)
    if value is None or value == "":
        return None
    if not isinstance(value, (str, int, float)):
        raise ValueError(f"{name} must be a string")
    return str(value)[:limit]


def _mapping(item: dict[str, Any], name: str) -> dict[str, Any]:
    value = item.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _record(provider: str, account_id: str, item: Any) -> ResourceRecord:
    if not isinstance(item, dict):
        raise ValueError("each resource must be an object")
    resource_id = _optional_text(item, "resource_id")
    if not resource_id:
        raise ValueError("resource_id is required")
    resource_type = _optional_text(item, "resource_type", 32)
    if not resource_type:
        raise ValueError("resource_type is required")
    if resource_type not in RESOURCE_TYPES[provider]:
        raise ValueError(f"{resource_type!r} is not a valid {provider} resource_type")

    size = item.get("size_gb")
    if size is not None and (isinstance(size, bool) or not isinstance(size, (int, float))):
        raise ValueError("size_gb must be a number")
    created = item.get("created_at")
    try:
        created_at = parse_date(str(created)) if created else None
    except ValueError:
        raise ValueError("created_at must be an ISO 8601 date") from None

    tags = {str(k): "" if v is None else str(v) for k, v in _mapping(item, "tags").items()}
    key = resource_key(resource_id)
    assert key is not None
    return ResourceRecord(
        provider=provider,
        account_id=account_id,
        resource_key=key,
        resource_id=resource_id,
        resource_type=resource_type,
        region=(_optional_text(item, "region", 64) or "").lower() or None,
        name=_optional_text(item, "name", 255),
        state=_optional_text(item, "state", 64),
        attached_to=_optional_text(item, "attached_to"),
        size_gb=int(size) if size is not None else None,
        created_at=created_at,
        attributes=_mapping(item, "attributes"),
        metrics=_mapping(item, "metrics"),
        tags=tags,
    )


def parse_inventory(data: dict[str, Any]) -> InventoryResult:
    problems: list[str] = []
    if data.get("schema_version") != "1.0":
        problems.append('schema_version must be "1.0"')
    provider = data.get("provider")
    if provider not in RESOURCE_TYPES:
        problems.append(f"provider must be one of {sorted(RESOURCE_TYPES)}")
    account_id = data.get("account_id")
    if not isinstance(account_id, str) or not account_id.strip():
        problems.append("account_id is required")
    resources = data.get("resources")
    if not isinstance(resources, list):
        problems.append("resources must be a list")
    collected_at = None
    if data.get("collected_at"):
        try:
            collected_at = parse_date(str(data["collected_at"]))
        except ValueError:
            problems.append("collected_at must be an ISO 8601 date")
    if problems:
        raise InvalidInventory(problems)

    assert isinstance(provider, str) and isinstance(account_id, str)
    assert isinstance(resources, list)
    result = InventoryResult(provider, account_id.strip()[:64], collected_at)
    for number, item in enumerate(resources, start=1):
        try:
            result.records.append(_record(provider, result.account_id, item))
        except ValueError as error:
            result.errors.append(RowError(row=number, reason=str(error)))
    return result
