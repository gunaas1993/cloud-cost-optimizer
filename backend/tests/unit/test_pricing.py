from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.pricing import attribute_cost, estimate, severity
from app.rules.base import FindingDraft
from app.rules.context import CostEntry, CostIndex

END = datetime(2026, 12, 1, tzinfo=UTC)


def entry(key, cost, days=30, usage_type="USE1-EBS:VolumeUsage.gp3", account="111111111111"):
    return CostEntry(
        account,
        "us-east-1",
        key,
        usage_type,
        Decimal(cost),
        Decimal(0),
        END - timedelta(days=days),
        END,
    )


def draft(rule_id="AWS-EBS-UNATTACHED", resource_type="ebs_volume", key="vol-1", **inputs):
    return FindingDraft(
        rule_id=rule_id,
        provider="aws",
        account_id="111111111111",
        region="us-east-1",
        resource_key=key,
        resource_id=key,
        resource_type=resource_type,
        resource_name=None,
        title="t",
        category="unattached_storage",
        confidence="high",
        evidence=[],
        recommended_action="a",
        estimate_inputs=inputs,
    )


def test_billing_cost_over_30_days():
    result = attribute_cost(draft(), CostIndex(30, [entry("vol-1", "8.000010")]))
    assert result.monthly_cost == Decimal("8.00")
    assert result.cost_source == "billing"
    assert result.basis == "8.00 USD billed over 30 days"


def test_billing_cost_is_scaled_to_30_days():
    result = attribute_cost(
        draft(rule_id="AWS-EIP-IDLE", resource_type="elastic_ip", key="eipalloc-1"),
        CostIndex(30, [entry("eipalloc-1", "2.40", days=20, usage_type="PublicIPv4:IdleAddress")]),
    )
    assert result.monthly_cost == Decimal("3.60")
    assert result.basis == "2.40 USD billed over 20 days, scaled to 30 days"


def test_days_covered_is_capped_at_the_window():
    index = CostIndex(30, [entry("vol-1", "93.00", days=31)])
    assert attribute_cost(draft(), index).monthly_cost == Decimal("93.00")


def test_rounding_is_half_up():
    assert attribute_cost(draft(), CostIndex(30, [entry("vol-1", "0.005")])).monthly_cost == (
        Decimal("0.01")
    )


def test_elastic_ip_alternate_key():
    d = draft(
        rule_id="AWS-EIP-IDLE", resource_type="elastic_ip", key="eipalloc-1", public_ip="54.12.0.10"
    )
    index = CostIndex(30, [entry("ip:54.12.0.10", "3.60", usage_type="PublicIPv4:IdleAddress")])
    result = attribute_cost(d, index)
    assert result.monthly_cost == Decimal("3.60")
    assert result.cost_source == "billing"


def test_other_accounts_are_ignored():
    index = CostIndex(30, [entry("vol-1", "8.00", account="222222222222")])
    assert attribute_cost(draft(volume_type="gp3", size_gb=1), index).cost_source == "estimate"


def test_stopped_instance_uses_its_volumes():
    d = draft(
        rule_id="AWS-EC2-STOPPED",
        resource_type="ec2_instance",
        key="i-1",
        volume_ids=["vol-9"],
        volumes=[{"volume_type": "gp3", "size_gb": 200}],
    )
    index = CostIndex(30, [entry("vol-9", "16.00"), entry("i-1", "50.00")])
    assert attribute_cost(d, index).monthly_cost == Decimal("16.00")
    no_billing = attribute_cost(d, CostIndex(30, []))
    assert no_billing.monthly_cost == Decimal("16.00")
    assert no_billing.cost_source == "estimate"


def test_stopped_instance_with_a_missing_volume_is_unknown():
    d = draft(
        rule_id="AWS-EC2-STOPPED",
        resource_type="ec2_instance",
        key="i-1",
        volume_ids=["vol-9", "vol-gone"],
        volumes=[{"volume_type": "gp3", "size_gb": 200}, {}],
    )
    result = attribute_cost(d, CostIndex(30, []))
    assert result.monthly_cost == Decimal("0.00")
    assert result.cost_source == "unknown"


@pytest.mark.parametrize(
    ("hours", "shown"),
    [(36, "1.5 days"), (2, "0.08 days")],
)
def test_partial_days_are_rounded_in_the_basis(hours, shown):
    short = CostEntry(
        "111111111111",
        "us-east-1",
        "vol-1",
        "USE1-EBS:VolumeUsage.gp3",
        Decimal("1.00"),
        Decimal(0),
        END - timedelta(hours=hours),
        END,
    )
    assert shown in attribute_cost(draft(), CostIndex(30, [short])).basis


@pytest.mark.parametrize(
    ("resource_type", "inputs", "expected", "basis_part"),
    [
        (
            "ebs_volume",
            {"volume_type": "gp3", "size_gb": 100},
            "8.00",
            "0.08 USD per GB-month x 100 GB",
        ),
        ("ebs_volume", {"volume_type": "gp3", "size_gb": 1}, "0.08", "x 1 GB"),
        ("ebs_volume", {"volume_type": "gp2", "size_gb": 500}, "50.00", "0.10 USD"),
        ("ebs_volume", {"volume_type": "io1", "size_gb": 50}, "6.25", "0.125 USD"),
        ("ebs_volume", {"volume_type": "io2", "size_gb": 8}, "1.00", ""),
        ("ebs_volume", {"volume_type": "st1", "size_gb": 100}, "4.50", ""),
        ("ebs_volume", {"volume_type": "sc1", "size_gb": 100}, "1.50", ""),
        ("ebs_snapshot", {"size_gb": 100}, "5.00", "0.05 USD per GB-month"),
        ("elastic_ip", {}, "3.65", "0.005 USD per hour x 730 hours"),
        ("nat_gateway", {}, "32.85", "0.045 USD per hour"),
        ("load_balancer", {}, "16.43", "0.0225 USD per hour"),
        (
            "ec2_instance",
            {"instance_type": "m5.xlarge"},
            "140.16",
            "0.192 USD per hour x 730 hours",
        ),
        ("ec2_instance", {"instance_type": "t3.micro"}, "7.59", ""),
        ("azure_disk", {"sku": "Premium_LRS", "size_gb": 256}, "34.56", "0.135 USD"),
        ("azure_disk", {"sku": "StandardSSD_LRS", "size_gb": 128}, "9.60", ""),
        ("azure_disk", {"sku": "Standard_LRS", "size_gb": 100}, "5.00", ""),
        ("azure_public_ip", {}, "3.65", ""),
        ("azure_snapshot", {"size_gb": 64}, "3.20", ""),
        ("azure_vm", {"vm_size": "Standard_D2s_v5"}, "70.08", ""),
    ],
)
def test_estimates(resource_type, inputs, expected, basis_part):
    result = estimate(draft(rule_id="ANY", resource_type=resource_type, **inputs))
    assert result is not None
    amount, basis = result
    assert amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == Decimal(expected)
    assert basis.startswith("us-east-1 list price: ")
    assert basis_part in basis


@pytest.mark.parametrize(
    ("resource_type", "inputs"),
    [
        ("ec2_instance", {"instance_type": "x2iedn.xlarge"}),
        ("ebs_volume", {"volume_type": "gp3", "size_gb": None}),
        ("azure_vm", {"vm_size": "Standard_X99"}),
        ("ami", {}),
    ],
)
def test_no_estimate(resource_type, inputs):
    assert estimate(draft(rule_id="ANY", resource_type=resource_type, **inputs)) is None


def test_unknown_instance_type_costs_zero_and_is_unknown():
    d = draft(
        rule_id="AWS-EC2-IDLE",
        resource_type="ec2_instance",
        key="i-1",
        instance_type="x2iedn.xlarge",
    )
    result = attribute_cost(d, CostIndex(30, []))
    assert result.monthly_cost == Decimal("0.00")
    assert result.cost_source == "unknown"
    assert result.basis == "No billing data and no list price for x2iedn.xlarge"


def test_estimate_result():
    d = draft(volume_type="gp3", size_gb=1)
    result = attribute_cost(d, CostIndex(30, []))
    assert result.monthly_cost == Decimal("0.08")
    assert result.cost_source == "estimate"
    assert result.basis == "us-east-1 list price: 0.08 USD per GB-month x 1 GB"


@pytest.mark.parametrize(
    ("cost", "expected"),
    [
        ("0.00", "low"),
        ("19.99", "low"),
        ("20.00", "medium"),
        ("99.99", "medium"),
        ("100.00", "high"),
        ("140.16", "high"),
    ],
)
def test_severity_bands(cost, expected):
    assert severity(Decimal(cost)) == expected
