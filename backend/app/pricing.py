"""Bundled price table and cost attribution (design sections 8.4 and 8.5).

Billing rows come first. Without them, a finding is priced from us-east-1 list prices in
USD, and its cost basis starts with "us-east-1 list price:" (assumption A5).
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ingest.keys import elastic_ip_key
from app.rules.base import CostSource, FindingDraft, Severity
from app.rules.context import CostIndex

MONTH_HOURS = Decimal(730)
CENT = Decimal("0.01")
ONE_HOUR_IN_DAYS = Decimal(1) / 24

EBS_GB_MONTH = {
    "gp3": Decimal("0.08"),
    "gp2": Decimal("0.10"),
    "io1": Decimal("0.125"),
    "io2": Decimal("0.125"),
    "st1": Decimal("0.045"),
    "sc1": Decimal("0.015"),
}
SNAPSHOT_GB_MONTH = Decimal("0.05")
PUBLIC_IPV4_HOUR = Decimal("0.005")
NAT_HOUR = Decimal("0.045")
LOAD_BALANCER_HOUR = Decimal("0.0225")
EC2_HOUR = {
    "t3.micro": Decimal("0.0104"),
    "t3.small": Decimal("0.0208"),
    "t3.medium": Decimal("0.0416"),
    "t3.large": Decimal("0.0832"),
    "m5.large": Decimal("0.096"),
    "m5.xlarge": Decimal("0.192"),
    "c5.large": Decimal("0.085"),
    "r5.large": Decimal("0.126"),
}
AZURE_DISK_GB_MONTH = {
    "Standard_LRS": Decimal("0.05"),
    "StandardSSD_LRS": Decimal("0.075"),
    "Premium_LRS": Decimal("0.135"),
}
AZURE_PUBLIC_IP_HOUR = Decimal("0.005")
AZURE_SNAPSHOT_GB_MONTH = Decimal("0.05")
AZURE_VM_HOUR = {
    "Standard_B2s": Decimal("0.0416"),
    "Standard_D2s_v5": Decimal("0.096"),
    "Standard_D4s_v5": Decimal("0.192"),
}


@dataclass(frozen=True)
class CostResult:
    """A finding's monthly cost, where it came from, and the text that explains it."""

    monthly_cost: Decimal
    cost_source: CostSource
    basis: str


def money(value: Decimal) -> Decimal:
    """Round to cents, half up (design 8.4)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def severity(monthly_cost: Decimal) -> Severity:
    """High from 100 USD a month, medium from 20, low below (R4.5)."""
    if monthly_cost >= 100:
        return "high"
    if monthly_cost >= 20:
        return "medium"
    return "low"


def _fmt(price: Decimal) -> str:
    """A price with at least two decimals and no trailing zeros past them: 0.08, 0.0225."""
    text = f"{price.normalize():f}"
    return text if len(text.partition(".")[2]) >= 2 else f"{price:.2f}"


def _per_gb(price: Decimal, size: Any) -> tuple[Decimal, str] | None:
    if size is None:
        return None
    gb = Decimal(str(size))
    return price * gb, f"{_fmt(price)} USD per GB-month x {gb.normalize():f} GB"


def _hourly(price: Decimal) -> tuple[Decimal, str]:
    return price * MONTH_HOURS, f"{_fmt(price)} USD per hour x 730 hours"


def _resource_estimate(resource_type: str, inputs: dict[str, Any]) -> tuple[Decimal, str] | None:
    """The list price of one resource, or None when its type or size has no price."""
    if resource_type == "ebs_volume":
        price = EBS_GB_MONTH.get(str(inputs.get("volume_type")))
        return _per_gb(price, inputs.get("size_gb")) if price else None
    if resource_type == "ebs_snapshot":
        return _per_gb(SNAPSHOT_GB_MONTH, inputs.get("size_gb"))
    if resource_type == "elastic_ip":
        return _hourly(PUBLIC_IPV4_HOUR)
    if resource_type == "nat_gateway":
        return _hourly(NAT_HOUR)
    if resource_type == "load_balancer":
        return _hourly(LOAD_BALANCER_HOUR)
    if resource_type == "ec2_instance":
        price = EC2_HOUR.get(str(inputs.get("instance_type")))
        return _hourly(price) if price else None
    if resource_type == "azure_disk":
        price = AZURE_DISK_GB_MONTH.get(str(inputs.get("sku")))
        return _per_gb(price, inputs.get("size_gb")) if price else None
    if resource_type == "azure_public_ip":
        return _hourly(AZURE_PUBLIC_IP_HOUR)
    if resource_type == "azure_snapshot":
        return _per_gb(AZURE_SNAPSHOT_GB_MONTH, inputs.get("size_gb"))
    if resource_type == "azure_vm":
        price = AZURE_VM_HOUR.get(str(inputs.get("vm_size")))
        return _hourly(price) if price else None
    return None


def _volumes_estimate(volumes: list[dict[str, Any]]) -> tuple[Decimal, str] | None:
    """The summed list price of several EBS volumes, or None if any one has no price."""
    parts = [_resource_estimate("ebs_volume", v) for v in volumes]
    if not parts or None in parts:
        return None
    priced = [p for p in parts if p is not None]
    return sum((amount for amount, _ in priced), Decimal(0)), "; ".join(t for _, t in priced)


def estimate(draft: FindingDraft) -> tuple[Decimal, str] | None:
    """A draft's monthly list-price estimate and its explanation, or None without a price."""
    if draft.rule_id == "AWS-EC2-STOPPED":
        # A stopped instance has no compute charge; the volumes termination deletes do.
        parts = _volumes_estimate(draft.estimate_inputs.get("volumes") or [])
    else:
        parts = _resource_estimate(draft.resource_type, draft.estimate_inputs)
    if parts is None:
        return None
    return parts[0], f"us-east-1 list price: {parts[1]}"


def cost_keys(draft: FindingDraft) -> list[str]:
    """The resource keys whose billing rows make up a draft's cost.

    A stopped instance costs what its deleted-on-termination volumes cost. An Elastic IP
    may be billed under its address as well as its allocation ID.
    """
    if draft.rule_id == "AWS-EC2-STOPPED":
        return list(draft.estimate_inputs.get("volume_ids") or [])
    keys = [draft.resource_key]
    if draft.resource_type == "elastic_ip":
        alternate = elastic_ip_key(draft.estimate_inputs.get("public_ip"))
        if alternate and alternate != draft.resource_key:
            keys.append(alternate)
    return keys


def attribute_cost(draft: FindingDraft, costs: CostIndex) -> CostResult:
    """Price a draft: billed cost scaled to 30 days, else a list price, else 0 and unknown."""
    entries = costs.for_keys(draft.account_id, cost_keys(draft))
    if entries:
        total = sum((e.cost for e in entries), Decimal(0))
        covered = max(e.last_end for e in entries) - min(e.first_start for e in entries)
        days = Decimal(covered // timedelta(seconds=1)) / 86400
        days = min(max(days, ONE_HOUR_IN_DAYS), Decimal(costs.window_days))
        monthly = money(total * 30 / days)
        # Whole days print as "30"; part days keep a decimal, or two below one day.
        shown = days.quantize(Decimal("0.01") if days < 1 else Decimal("0.1")).normalize()
        basis = f"{money(total)} USD billed over {shown:f} days"
        if days != 30:
            basis += ", scaled to 30 days"
        return CostResult(monthly, "billing", basis)
    estimated = estimate(draft)
    if estimated is not None:
        return CostResult(money(estimated[0]), "estimate", estimated[1])
    what = (
        draft.estimate_inputs.get("instance_type")
        or draft.estimate_inputs.get("vm_size")
        or draft.estimate_inputs.get("volume_type")
        or draft.resource_type
    )
    return CostResult(Decimal("0.00"), "unknown", f"No billing data and no list price for {what}")
