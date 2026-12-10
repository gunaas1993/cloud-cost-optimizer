"""Plain data classes shared by the parsers and services (design sections 6.2 and 6.3)."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

ChargeType = Literal["usage", "credit", "refund", "tax", "other"]


@dataclass(frozen=True)
class CostLineItem:
    provider: str
    account_id: str
    usage_start: datetime
    usage_end: datetime
    service: str
    usage_type: str
    resource_id: str | None
    resource_key: str | None
    region: str | None
    quantity: Decimal
    unit: str | None
    cost: Decimal
    currency: str
    charge_type: ChargeType
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ResourceRecord:
    provider: str
    account_id: str
    resource_key: str
    resource_id: str
    resource_type: str
    region: str | None
    name: str | None = None
    state: str | None = None
    attached_to: str | None = None
    size_gb: int | None = None
    created_at: datetime | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    tags: dict[str, str] = field(default_factory=dict)
