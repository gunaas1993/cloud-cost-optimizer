"""Bundled price table and cost attribution (design sections 8.4 and 8.5).

Prices are us-east-1 list prices in USD. Every estimate is labeled
"estimate (us-east-1 list price)" (assumption A5).
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.ingest.keys import elastic_ip_key
from app.rules.base import FindingDraft
from app.rules.context import CostIndex

MONTH_HOURS = Decimal(730)
CENT = Decimal("0.01")
ESTIMATE_LABEL = "estimate (us-east-1 list price)"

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
    monthly_cost: Decimal
    cost_source: str  # billing, estimate, unknown
    basis: str


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def severity(monthly_cost: Decimal) -> str:
    if monthly_cost >= 100:
        return "high"
    if monthly_cost >= 20:
        return "medium"
    return "low"


def _fmt(price: Decimal) -> str:
    text = f"{price.normalize():f}"
    return f"{price:.2f}" if len(text.split(".")[-1]) < 2 or "." not in text else text


def _per_gb(price: Decimal, size: Any) -> tuple[Decimal, str] | None:
    if size is None:
        return None
    gb = Decimal(str(size))
    return price * gb, f"{_fmt(price)} USD per GB-month x {gb.normalize():f} GB"


def _hourly(price: Decimal) -> tuple[Decimal, str]:
    return price * MONTH_HOURS, f"{_fmt(price)} USD per hour x 730 hours"


def _estimate_parts(resource_type: str, inputs: dict[str, Any]) -> tuple[Decimal, str] | None:
    if resource_type == "ec2_instance" and "volumes" in inputs:
        parts = [_estimate_parts("ebs_volume", v) for v in inputs["volumes"]]
        if not parts or any(p is None for p in parts):
            return None
        total = sum((p[0] for p in parts if p), Decimal(0))
        return total, "; ".join(p[1] for p in parts if p)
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


def estimate(resource_type: str, inputs: dict[str, Any]) -> tuple[Decimal, str] | None:
    """Monthly list-price estimate and its explanation, or None when no price applies."""
    parts = _estimate_parts(resource_type, inputs)
    if parts is None:
        return None
    return parts[0], f"us-east-1 list price: {parts[1]}"


def cost_keys(draft: FindingDraft) -> list[str]:
    if draft.rule_id == "AWS-EC2-STOPPED":
        # A stopped instance has no compute charge; the volumes termination deletes do.
        return list(draft.estimate_inputs.get("volume_ids") or [])
    keys = [draft.resource_key]
    if draft.resource_type == "elastic_ip":
        alternate = elastic_ip_key(draft.estimate_inputs.get("public_ip"))
        if alternate and alternate != draft.resource_key:
            keys.append(alternate)
    return keys


def attribute_cost(draft: FindingDraft, costs: CostIndex) -> CostResult:
    entries = costs.for_keys(draft.account_id, cost_keys(draft))
    if entries:
        total = sum((e.cost for e in entries), Decimal(0))
        first = min(e.first_start for e in entries)
        last = max(e.last_end for e in entries)
        days = Decimal((last - first).total_seconds()) / Decimal(86400)
        days = min(max(days, Decimal(1) / 24), Decimal(costs.window_days))
        monthly = money(total * 30 / days)
        days_text = f"{days.normalize():f}" if days != days.to_integral() else f"{int(days)}"
        basis = f"{money(total)} USD billed over {days_text} days"
        if days != 30:
            basis += ", scaled to 30 days"
        return CostResult(monthly, "billing", basis)
    estimated = estimate(draft.resource_type, draft.estimate_inputs)
    if estimated is not None:
        return CostResult(money(estimated[0]), "estimate", estimated[1])
    what = (
        draft.estimate_inputs.get("instance_type")
        or draft.estimate_inputs.get("vm_size")
        or draft.estimate_inputs.get("volume_type")
        or draft.resource_type
    )
    return CostResult(Decimal("0.00"), "unknown", f"No billing data and no list price for {what}")
