"""RuleContext, CostIndex, and thresholds (design sections 8.1, 8.3, 8.4)."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.ingest.keys import elastic_ip_key
from app.ingest.records import ResourceRecord
from app.models import CostLineItem


@dataclass(frozen=True)
class RuleThresholds:
    """Rule thresholds and disabled rules (design 8.3), with the CCO_* defaults."""

    billing_window_days: int = 30
    ec2_idle_cpu_avg_pct: float = 5
    ec2_idle_cpu_max_pct: float = 15
    ec2_idle_lookback_days: int = 14
    ec2_idle_min_days: int = 7
    ec2_stopped_days: int = 30
    snapshot_age_days: int = 90
    elb_idle_lcu_max: float = 1
    nat_idle_gb_max: float = 1
    rules_disabled: tuple[str, ...] = ()

    @classmethod
    def from_settings(cls, settings: Settings) -> "RuleThresholds":
        """The thresholds the server is configured with."""
        return cls(
            billing_window_days=settings.billing_window_days,
            ec2_idle_cpu_avg_pct=settings.rule_ec2_idle_cpu_avg_pct,
            ec2_idle_cpu_max_pct=settings.rule_ec2_idle_cpu_max_pct,
            ec2_idle_lookback_days=settings.rule_ec2_idle_lookback_days,
            ec2_idle_min_days=settings.rule_ec2_idle_min_days,
            ec2_stopped_days=settings.rule_ec2_stopped_days,
            snapshot_age_days=settings.rule_snapshot_age_days,
            elb_idle_lcu_max=settings.rule_elb_idle_lcu_max,
            nat_idle_gb_max=settings.rule_nat_idle_gb_max,
            rules_disabled=tuple(settings.rules_disabled),
        )

    def params(self) -> dict[str, Any]:
        """The thresholds as stored on analysis_run.params and shown by GET /rules."""
        out: dict[str, Any] = {}
        for name, value in self.__dict__.items():
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            out[name] = list(value) if isinstance(value, tuple) else value
        return out


@dataclass(frozen=True)
class CostEntry:
    """Billed usage of one resource and usage type in the window, summed over its rows."""

    account_id: str
    region: str | None
    resource_key: str
    usage_type: str
    cost: Decimal
    quantity: Decimal
    first_start: datetime
    last_end: datetime


@dataclass
class CostIndex:
    """Usage cost per account, region, resource_key, and usage_type in the billing window."""

    window_days: int = 30
    entries: list[CostEntry] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._by_key: dict[tuple[str, str], list[CostEntry]] = defaultdict(list)
        for entry in self.entries:
            self._by_key[(entry.account_id, entry.resource_key)].append(entry)

    @classmethod
    def build(cls, session: Session, window_days: int) -> "CostIndex":
        """Sum usage rows that overlap each account's billing window.

        The window ends at the latest usage_end in the account's data, not today. A row
        that starts before the window but ends inside it counts whole, so a monthly row
        counts as a month (design 8.4).
        """
        latest = session.execute(
            select(CostLineItem.account_id, func.max(CostLineItem.usage_end))
            .where(CostLineItem.charge_type == "usage")
            .group_by(CostLineItem.account_id)
        ).all()
        entries: list[CostEntry] = []
        for account_id, last_end in latest:
            start = last_end - timedelta(days=window_days)
            rows = session.execute(
                select(
                    CostLineItem.region,
                    CostLineItem.resource_key,
                    CostLineItem.usage_type,
                    func.sum(CostLineItem.cost),
                    func.sum(CostLineItem.quantity),
                    func.min(CostLineItem.usage_start),
                    func.max(CostLineItem.usage_end),
                )
                .where(
                    CostLineItem.account_id == account_id,
                    CostLineItem.charge_type == "usage",
                    CostLineItem.resource_key.is_not(None),
                    CostLineItem.usage_end > start,
                )
                .group_by(CostLineItem.region, CostLineItem.resource_key, CostLineItem.usage_type)
            ).all()
            for region, key, usage_type, cost, quantity, first, last in rows:
                entries.append(
                    CostEntry(
                        account_id=account_id,
                        region=region,
                        resource_key=key,
                        usage_type=usage_type,
                        cost=_dec(cost),
                        quantity=_dec(quantity),
                        first_start=_utc(first),
                        last_end=_utc(last),
                    )
                )
        return cls(window_days=window_days, entries=entries)

    def for_keys(self, account_id: str, keys: list[str]) -> list[CostEntry]:
        """Every entry of these resource keys in one account."""
        found: list[CostEntry] = []
        for key in dict.fromkeys(keys):
            found.extend(self._by_key.get((account_id, key), []))
        return found


SIX_PLACES = Decimal("0.000001")


def _dec(value: Any) -> Decimal:
    """SQLite sums Numeric columns as floats, so round back to the stored 6 places."""
    return Decimal(str(value or 0)).quantize(SIX_PLACES)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@dataclass
class RuleContext:
    """Everything a rule reads: live resources by type, known keys, costs, now, thresholds."""

    resources_by_type: dict[str, list[ResourceRecord]]  # excludes gone=True
    known_keys: set[str]  # keys of all resource rows (gone too), plus Elastic IP alternates
    costs: CostIndex
    now: datetime
    thresholds: RuleThresholds = field(default_factory=RuleThresholds)

    def resources(self, resource_type: str) -> list[ResourceRecord]:
        """Live resources of one type."""
        return self.resources_by_type.get(resource_type, [])


def eip_alternate_keys(resources: Iterable[ResourceRecord]) -> set[str]:
    """The `ip:<address>` keys under which billing may name these Elastic IPs (assumption A2)."""
    return {
        key
        for r in resources
        if r.resource_type == "elastic_ip"
        and (key := elastic_ip_key(r.attributes.get("public_ip")))
    }
