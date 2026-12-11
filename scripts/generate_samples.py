"""Generate the deterministic sample dataset in samples/ (design section 16, seed 42).

Every file describes the same resources, so billing rows and inventory records match by
resource key. The script also writes samples/EXPECTED_FINDINGS.md: the exact findings
the golden test expects. Those values are computed here from the scenario, with a
separate and deliberately simple calculation, not by running the application.

Running the script twice produces byte-identical files.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples"

SEED = 42
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)  # the golden test pins the clock here
PERIOD_START = datetime(2026, 11, 1, tzinfo=UTC)
DAYS = 30  # the 30 days ending on 2026-11-30
COLLECTED_AT = "2026-12-11T08:00:00Z"

AWS_ACCOUNT = "111111111111"
AZ_SUB = "00000000-0000-0000-0000-000000000001"
AZ_PREFIX = f"/subscriptions/{AZ_SUB}/resourceGroups"

REGION_PREFIX = {"us-east-1": "USE1-", "eu-west-1": "EUW1-"}
MONTH_HOURS = Decimal(730)
SIX = Decimal("0.000001")
CENT = Decimal("0.01")

# Bundled us-east-1 list prices used to build the sample bills (design section 8.5).
EBS_GB_MONTH = {"gp3": Decimal("0.08"), "gp2": Decimal("0.10"), "io1": Decimal("0.125")}
SNAPSHOT_GB_MONTH = Decimal("0.05")
EC2_HOURLY = {
    "t3.small": Decimal("0.0208"),
    "t3.medium": Decimal("0.0416"),
    "t3.large": Decimal("0.0832"),
    "m5.large": Decimal("0.096"),
    "m5.xlarge": Decimal("0.192"),
    "c5.large": Decimal("0.085"),
    "r5.large": Decimal("0.126"),
}
IPV4_HOURLY = Decimal("0.005")
ALB_HOURLY = Decimal("0.0225")
LCU_HOURLY = Decimal("0.008")
NAT_HOURLY = Decimal("0.045")
NAT_PER_GB = Decimal("0.045")
AZ_DISK_GB_MONTH = {
    "Standard_LRS": Decimal("0.05"),
    "StandardSSD_LRS": Decimal("0.075"),
    "Premium_LRS": Decimal("0.135"),
}
AZ_VM_HOURLY = {
    "Standard_B2s": Decimal("0.0416"),
    "Standard_D2s_v5": Decimal("0.096"),
    "Standard_D4s_v5": Decimal("0.192"),
}


def q6(value: Decimal) -> Decimal:
    return value.quantize(SIX, rounding=ROUND_HALF_UP)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def days_before_now(days: int) -> str:
    return iso(NOW - timedelta(days=days))


# --------------------------------------------------------------------------- scenario


@dataclass
class Charge:
    """One daily billing line repeated over a range of days."""

    provider: str
    account_id: str
    region: str
    service: str  # CUR product code or Azure meter category
    usage_type: str  # CUR usage type, or Azure "MeterSubCategory/MeterName"
    resource_id: str | None
    quantity: Decimal  # per day
    unit: str
    cost: Decimal  # per day
    tags: dict[str, str] = field(default_factory=dict)
    first_day: int = 0  # 0 = 1 November
    charge_type: str = "Usage"
    meter_name: str = ""  # Azure only
    meter_sub_category: str = ""  # Azure only


@dataclass
class Expected:
    rule_id: str
    provider: str
    resource_id: str
    resource_type: str
    region: str
    cost_keys: list[str] | None  # billing keys that price this finding; None = estimate
    estimate: Decimal | None = None
    note: str = ""


charges: list[Charge] = []
aws_resources: list[dict] = []
azure_resources: list[dict] = []
expected: list[Expected] = []
decoys: list[str] = []
rng = random.Random(SEED)  # noqa: S311 - deterministic sample data, not crypto


def rand_hex(n: int = 17) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(n))


def aws_resource(**fields) -> dict:
    record = {
        "resource_id": fields.pop("resource_id"),
        "resource_type": fields.pop("resource_type"),
        "region": fields.pop("region", "us-east-1"),
        "name": fields.pop("name", None),
        "state": fields.pop("state"),
        "attached_to": fields.pop("attached_to", None),
        "size_gb": fields.pop("size_gb", None),
        "created_at": fields.pop("created_at", None),
        "attributes": fields.pop("attributes", {}),
        "metrics": fields.pop("metrics", {}),
        "tags": fields.pop("tags", {}),
    }
    assert not fields, fields
    aws_resources.append(record)
    return record


def azure_resource(**fields) -> dict:
    record = aws_resource(**fields)
    aws_resources.pop()
    azure_resources.append(record)
    return record


def ebs_charge(volume_id: str, region: str, volume_type: str, size: int, tags=None, first_day=0):
    monthly = EBS_GB_MONTH[volume_type] * size
    charges.append(
        Charge(
            "aws",
            AWS_ACCOUNT,
            region,
            "AmazonEC2",
            f"{REGION_PREFIX[region]}EBS:VolumeUsage.{volume_type}",
            volume_id,
            q6(Decimal(size) / DAYS),
            "GB-Mo",
            q6(monthly / DAYS),
            tags or {},
            first_day,
        )
    )


def snapshot_charge(snapshot_id: str, region: str, size: int, tags=None):
    arn = f"arn:aws:ec2:{region}:{AWS_ACCOUNT}:snapshot/{snapshot_id}"
    charges.append(
        Charge(
            "aws",
            AWS_ACCOUNT,
            region,
            "AmazonEC2",
            f"{REGION_PREFIX[region]}EBS:SnapshotUsage",
            arn,
            q6(Decimal(size) / DAYS),
            "GB-Mo",
            q6(SNAPSHOT_GB_MONTH * size / DAYS),
            tags or {},
        )
    )


def hourly_charge(
    provider,
    account,
    region,
    service,
    usage_type,
    resource_id,
    hourly,
    unit="Hrs",
    tags=None,
    first_day=0,
    meter_sub_category="",
    meter_name="",
):
    charges.append(
        Charge(
            provider,
            account,
            region,
            service,
            usage_type,
            resource_id,
            Decimal(24),
            unit,
            q6(hourly * 24),
            tags or {},
            first_day,
            meter_sub_category=meter_sub_category,
            meter_name=meter_name,
        )
    )


def instance_charge(instance_id: str, region: str, instance_type: str, tags=None):
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        region,
        "AmazonEC2",
        f"{REGION_PREFIX[region]}BoxUsage:{instance_type}",
        instance_id,
        EC2_HOURLY[instance_type],
        tags=tags,
    )


def build_aws() -> None:
    use1, euw1 = "us-east-1", "eu-west-1"

    # ---- Waste: 3 unattached volumes -------------------------------------------------
    vol_a = "vol-0a1b2c3d4e5f60718"  # the worked example volume (design section 18)
    aws_resource(
        resource_id=vol_a,
        resource_type="ebs_volume",
        region=use1,
        name="old-build-cache",
        state="available",
        size_gb=100,
        created_at="2026-03-02T10:00:00Z",
        attributes={"volume_type": "gp3", "iops": 3000},
        tags={"Name": "old-build-cache", "team": "ci"},
    )
    ebs_charge(vol_a, use1, "gp3", 100, {"team": "ci"})
    expected.append(Expected("AWS-EBS-UNATTACHED", "aws", vol_a, "ebs_volume", use1, [vol_a]))

    vol_b = "vol-0d4e5f60718293a4b"
    aws_resource(
        resource_id=vol_b,
        resource_type="ebs_volume",
        region=euw1,
        name="legacy-db-data",
        state="available",
        size_gb=500,
        created_at="2025-09-14T08:30:00Z",
        attributes={"volume_type": "gp2", "iops": 1500},
        tags={"Name": "legacy-db-data", "team": "data"},
    )
    ebs_charge(vol_b, euw1, "gp2", 500, {"team": "data"})
    expected.append(Expected("AWS-EBS-UNATTACHED", "aws", vol_b, "ebs_volume", euw1, [vol_b]))

    vol_c = "vol-0e5f60718293a4b5c"  # created after the billing period: priced by estimate
    aws_resource(
        resource_id=vol_c,
        resource_type="ebs_volume",
        region=use1,
        name="perf-test-scratch",
        state="available",
        size_gb=50,
        created_at="2026-12-05T14:00:00Z",
        attributes={"volume_type": "io1", "iops": 2500},
        tags={"Name": "perf-test-scratch", "team": "perf"},
    )
    expected.append(
        Expected(
            "AWS-EBS-UNATTACHED",
            "aws",
            vol_c,
            "ebs_volume",
            use1,
            None,
            EBS_GB_MONTH["io1"] * 50,
            "created after the billing period, so estimated",
        )
    )

    # ---- Waste: 2 idle Elastic IPs in the inventory, 1 known only from billing --------
    eip_a, eip_a_ip = "eipalloc-0a11b22c33d44e55f", "3.208.15.40"
    aws_resource(
        resource_id=eip_a,
        resource_type="elastic_ip",
        region=use1,
        name="old-vpn-endpoint",
        state="unassociated",
        created_at="2025-11-02T12:00:00Z",
        attributes={"allocation_id": eip_a, "public_ip": eip_a_ip, "association_id": None},
        tags={"Name": "old-vpn-endpoint"},
    )
    hourly_charge(
        "aws", AWS_ACCOUNT, use1, "AmazonEC2", "USE1-PublicIPv4:IdleAddress", eip_a, IPV4_HOURLY
    )
    expected.append(Expected("AWS-EIP-IDLE", "aws", eip_a, "elastic_ip", use1, [eip_a]))

    eip_b, eip_b_ip = "eipalloc-0b22c33d44e55f660", "54.12.0.10"
    aws_resource(
        resource_id=eip_b,
        resource_type="elastic_ip",
        region=euw1,
        name="test-nat-ip",
        state="unassociated",
        created_at="2026-11-11T00:00:00Z",
        attributes={"allocation_id": eip_b, "public_ip": eip_b_ip, "association_id": None},
        tags={"Name": "test-nat-ip"},
    )
    # Billed under the IP address, not the allocation ID (assumption A2), for 20 days.
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        euw1,
        "AmazonEC2",
        "EUW1-PublicIPv4:IdleAddress",
        eip_b_ip,
        IPV4_HOURLY,
        first_day=10,
    )
    expected.append(
        Expected(
            "AWS-EIP-IDLE",
            "aws",
            eip_b,
            "elastic_ip",
            euw1,
            [f"ip:{eip_b_ip}"],
            note="billed under its IP address for 20 days",
        )
    )

    billing_only_ip = "52.4.200.17"
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        use1,
        "AmazonEC2",
        "USE1-PublicIPv4:IdleAddress",
        billing_only_ip,
        IPV4_HOURLY,
    )
    expected.append(
        Expected(
            "AWS-EIP-IDLE",
            "aws",
            billing_only_ip,
            "elastic_ip",
            use1,
            [f"ip:{billing_only_ip}"],
            note="not in the inventory: billing alone (R3.3)",
        )
    )

    # ---- Waste: idle m5.xlarge ----------------------------------------------------------
    idle_i = "i-0f1e2d3c4b5a69788"
    aws_resource(
        resource_id=idle_i,
        resource_type="ec2_instance",
        region=use1,
        name="reporting-batch",
        state="running",
        created_at="2025-06-20T09:00:00Z",
        attributes={"instance_type": "m5.xlarge", "attached_volume_ids": [], "kept_volume_ids": []},
        metrics={
            "cpu_avg_pct": 1.2,
            "cpu_max_pct": 6.0,
            "network_bytes_per_day": 1500000,
            "metric_days": 14,
        },
        tags={"Name": "reporting-batch", "team": "analytics"},
    )
    instance_charge(idle_i, use1, "m5.xlarge", {"team": "analytics"})
    expected.append(Expected("AWS-EC2-IDLE", "aws", idle_i, "ec2_instance", use1, [idle_i]))

    # ---- Waste: instance stopped 45 days ago with a 200 GB gp3 volume -----------------
    stopped_i, stopped_vol = "i-0a9b8c7d6e5f40312", "vol-0c7d6e5f4a3b21908"
    aws_resource(
        resource_id=stopped_i,
        resource_type="ec2_instance",
        region=use1,
        name="old-jenkins",
        state="stopped",
        created_at="2024-02-11T10:00:00Z",
        attributes={
            "instance_type": "t3.large",
            "stopped_since": days_before_now(45),
            "attached_volume_ids": [stopped_vol],
            "kept_volume_ids": [],
        },
        metrics={"metric_days": 0},
        tags={"Name": "old-jenkins", "team": "ci"},
    )
    aws_resource(
        resource_id=stopped_vol,
        resource_type="ebs_volume",
        region=use1,
        name="old-jenkins-root",
        state="in-use",
        attached_to=stopped_i,
        size_gb=200,
        created_at="2024-02-11T10:00:00Z",
        attributes={"volume_type": "gp3", "iops": 3000},
        tags={"Name": "old-jenkins-root"},
    )
    ebs_charge(stopped_vol, use1, "gp3", 200)
    expected.append(
        Expected(
            "AWS-EC2-STOPPED",
            "aws",
            stopped_i,
            "ec2_instance",
            use1,
            [stopped_vol],
            note="priced from its attached volume",
        )
    )

    # ---- Waste: 4 orphaned snapshots ----------------------------------------------------
    for snap_id, region, size, created in [
        ("snap-0a1a2b3c4d5e6f701", use1, 100, "2026-06-01T03:00:00Z"),
        ("snap-0b1a2b3c4d5e6f702", use1, 50, "2026-05-15T03:00:00Z"),
        ("snap-0c1a2b3c4d5e6f703", euw1, 200, "2026-03-10T03:00:00Z"),
        ("snap-0d1a2b3c4d5e6f704", use1, 20, "2026-08-01T03:00:00Z"),
    ]:
        aws_resource(
            resource_id=snap_id,
            resource_type="ebs_snapshot",
            region=region,
            name=f"backup-{snap_id[-3:]}",
            state="completed",
            size_gb=size,
            created_at=created,
            attributes={"source_volume_id": f"vol-0dead{snap_id[-12:]}", "used_by_ami_ids": []},
        )
        snapshot_charge(snap_id, region, size)
        expected.append(
            Expected("AWS-SNAPSHOT-ORPHANED", "aws", snap_id, "ebs_snapshot", region, [snap_id])
        )

    # ---- Waste: ALB with no healthy targets -------------------------------------------
    idle_alb = (
        f"arn:aws:elasticloadbalancing:{use1}:{AWS_ACCOUNT}"
        ":loadbalancer/app/staging-web/50dc6c495c0c9188"
    )
    aws_resource(
        resource_id=idle_alb,
        resource_type="load_balancer",
        region=use1,
        name="staging-web",
        state="active",
        created_at="2025-10-01T12:00:00Z",
        attributes={"type": "application", "healthy_target_count": 0, "arn": idle_alb},
        tags={"env": "staging"},
    )
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        use1,
        "AWSELB",
        "USE1-LoadBalancerUsage",
        idle_alb,
        ALB_HOURLY,
        tags={"env": "staging"},
    )
    expected.append(Expected("AWS-ELB-IDLE", "aws", idle_alb, "load_balancer", use1, [idle_alb]))

    # ---- Waste: NAT gateway with 0.2 GB processed (billing only) -----------------------
    nat = "nat-0a1b2c3d4e5f67890"
    hourly_charge("aws", AWS_ACCOUNT, use1, "AmazonEC2", "USE1-NatGateway-Hours", nat, NAT_HOURLY)
    nat_gb_per_day = q6(Decimal("0.2") / DAYS)
    charges.append(
        Charge(
            "aws",
            AWS_ACCOUNT,
            use1,
            "AmazonEC2",
            "USE1-NatGateway-Bytes",
            nat,
            nat_gb_per_day,
            "GB",
            q6(nat_gb_per_day * NAT_PER_GB),
        )
    )
    expected.append(
        Expected(
            "AWS-NAT-IDLE",
            "aws",
            nat,
            "nat_gateway",
            use1,
            [nat],
            note="billing only: 0.2 GB processed",
        )
    )

    # ---- Decoys: busy instances with attached volumes ---------------------------------
    busy = [("i-0c3d4e5f607182930", "m5.large", "api-server")] + [
        (f"i-0{rand_hex()}", t, n)
        for t, n in [
            ("t3.medium", "web-1"),
            ("c5.large", "worker-1"),
            ("r5.large", "cache-1"),
            ("t3.small", "bastion"),
        ]
    ]
    for index, (instance_id, instance_type, name) in enumerate(busy):
        volumes = ["vol-0b2c3d4e5f6071829"] if index == 0 else [f"vol-0{rand_hex()}"]
        if index == 1:
            volumes.append(f"vol-0{rand_hex()}")  # 6 attached volumes in total
        aws_resource(
            resource_id=instance_id,
            resource_type="ec2_instance",
            region=use1,
            name=name,
            state="running",
            created_at="2025-01-15T09:00:00Z",
            attributes={
                "instance_type": instance_type,
                "attached_volume_ids": volumes,
                "kept_volume_ids": [],
            },
            metrics={
                "cpu_avg_pct": round(rng.uniform(20, 70), 1),
                "cpu_max_pct": round(rng.uniform(75, 100), 1),
                "network_bytes_per_day": rng.randrange(10**8, 10**10),
                "metric_days": 14,
            },
            tags={"Name": name, "team": "platform"},
        )
        instance_charge(instance_id, use1, instance_type, {"team": "platform"})
        decoys.append(f"`{instance_id}`: running {instance_type}, busy CPU")
        for volume_id in volumes:
            size = 50 if volume_id == "vol-0b2c3d4e5f6071829" else rng.choice([20, 30, 80])
            aws_resource(
                resource_id=volume_id,
                resource_type="ebs_volume",
                region=use1,
                name=f"{name}-data",
                state="in-use",
                attached_to=instance_id,
                size_gb=size,
                created_at="2025-01-15T09:00:00Z",
                attributes={"volume_type": "gp3", "iops": 3000},
                tags={"Name": f"{name}-data"},
            )
            ebs_charge(volume_id, use1, "gp3", size)
            decoys.append(f"`{volume_id}`: volume attached to `{instance_id}`")

    eip_used, eip_used_ip = "eipalloc-0c33d44e55f660a71", "34.200.1.5"
    aws_resource(
        resource_id=eip_used,
        resource_type="elastic_ip",
        region=use1,
        name="api-ip",
        state="associated",
        created_at="2025-01-15T09:00:00Z",
        attributes={
            "allocation_id": eip_used,
            "public_ip": eip_used_ip,
            "association_id": "eipassoc-0a1b2c3d4e5f60789",
        },
        tags={"Name": "api-ip"},
    )
    hourly_charge(
        "aws", AWS_ACCOUNT, use1, "AmazonEC2", "USE1-PublicIPv4:InUseAddress", eip_used, IPV4_HOURLY
    )
    decoys.append(f"`{eip_used}`: Elastic IP associated with `i-0c3d4e5f607182930`")

    for days_old in (30, 10, 60):
        snap_id = f"snap-0{rand_hex()}"
        aws_resource(
            resource_id=snap_id,
            resource_type="ebs_snapshot",
            region=use1,
            name=f"nightly-{days_old}d",
            state="completed",
            size_gb=50,
            created_at=days_before_now(days_old),
            attributes={"source_volume_id": "vol-0b2c3d4e5f6071829", "used_by_ami_ids": []},
        )
        snapshot_charge(snap_id, use1, 50)
        decoys.append(f"`{snap_id}`: snapshot only {days_old} days old")

    ami_id = "ami-0123456789abcdef0"
    ami_snaps = [f"snap-0{rand_hex()}", f"snap-0{rand_hex()}"]
    aws_resource(
        resource_id=ami_id,
        resource_type="ami",
        region=use1,
        name="golden-image-2025",
        state="available",
        created_at="2025-12-01T00:00:00Z",
        attributes={"snapshot_ids": ami_snaps},
    )
    for snap_id in ami_snaps:
        aws_resource(
            resource_id=snap_id,
            resource_type="ebs_snapshot",
            region=use1,
            name="golden-image-2025",
            state="completed",
            size_gb=30,
            created_at="2025-12-01T00:00:00Z",
            attributes={
                "source_volume_id": f"vol-0dead{snap_id[-12:]}",
                "used_by_ami_ids": [ami_id],
            },
        )
        snapshot_charge(snap_id, use1, 30)
        decoys.append(f"`{snap_id}`: old snapshot used by AMI `{ami_id}`")

    busy_alb = (
        f"arn:aws:elasticloadbalancing:{use1}:{AWS_ACCOUNT}"
        ":loadbalancer/app/prod-web/7c1d2e3f4a5b6c7d"
    )
    aws_resource(
        resource_id=busy_alb,
        resource_type="load_balancer",
        region=use1,
        name="prod-web",
        state="active",
        created_at="2025-01-15T09:00:00Z",
        attributes={"type": "application", "healthy_target_count": 2, "arn": busy_alb},
        tags={"env": "prod"},
    )
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        use1,
        "AWSELB",
        "USE1-LoadBalancerUsage",
        busy_alb,
        ALB_HOURLY,
        tags={"env": "prod"},
    )
    hourly_charge(
        "aws",
        AWS_ACCOUNT,
        use1,
        "AWSELB",
        "USE1-LCUUsage",
        busy_alb,
        LCU_HOURLY * 3,
        unit="LCU-Hrs",
        tags={"env": "prod"},
    )
    decoys.append("`prod-web` load balancer: 2 healthy targets")

    # ---- Account-level lines that never count as waste (R1.9) -------------------------
    charges.append(
        Charge(
            "aws",
            AWS_ACCOUNT,
            use1,
            "AWSSupportBusiness",
            "Tax",
            None,
            Decimal(0),
            "",
            Decimal("12.34"),
            first_day=29,
            charge_type="Tax",
        )
    )
    charges.append(
        Charge(
            "aws",
            AWS_ACCOUNT,
            use1,
            "AmazonEC2",
            "Credit",
            None,
            Decimal(0),
            "",
            Decimal("-5.00"),
            first_day=29,
            charge_type="Credit",
        )
    )


def az_id(group: str, kind: str, name: str) -> str:
    return f"{AZ_PREFIX}/{group}/providers/{kind}/{name}"


def az_disk_charge(disk_id: str, sku: str, size: int, tier: str, tags=None):
    sub_category = {
        "Standard_LRS": "Standard HDD Managed Disks",
        "StandardSSD_LRS": "Standard SSD Managed Disks",
        "Premium_LRS": "Premium SSD Managed Disks",
    }[sku]
    charges.append(
        Charge(
            "azure",
            AZ_SUB,
            "eastus",
            "Storage",
            f"{sub_category}/{tier} LRS Disk",
            disk_id,
            q6(Decimal(1) / DAYS),
            "1/Month",
            q6(AZ_DISK_GB_MONTH[sku] * size / DAYS),
            tags or {},
            meter_sub_category=sub_category,
            meter_name=f"{tier} LRS Disk",
        )
    )


def az_vm_charge(vm_id: str, size: str, tags=None):
    series = "Dsv5 Series" if "D" in size.split("_")[1] else "BS Series"
    meter = size.replace("Standard_", "").replace("_", " ")
    hourly_charge(
        "azure",
        AZ_SUB,
        "eastus",
        "Virtual Machines",
        f"{series}/{meter}",
        vm_id,
        AZ_VM_HOURLY[size],
        unit="1 Hour",
        tags=tags,
        meter_sub_category=series,
        meter_name=meter,
    )


def az_pip_charge(pip_id: str, tags=None):
    hourly_charge(
        "azure",
        AZ_SUB,
        "eastus",
        "Virtual Network",
        "IP Addresses/Standard IPv4 Static Public IP",
        pip_id,
        IPV4_HOURLY,
        unit="1 Hour",
        tags=tags,
        meter_sub_category="IP Addresses",
        meter_name="Standard IPv4 Static Public IP",
    )


def build_azure() -> None:
    compute, network = "Microsoft.Compute", "Microsoft.Network"

    for name, sku, size, tier in [
        ("data-disk-old-01", "StandardSSD_LRS", 128, "E10"),
        ("sql-backup-disk", "Premium_LRS", 256, "P15"),
    ]:
        disk_id = az_id("RG-DATA", f"{compute}/disks", name)
        azure_resource(
            resource_id=disk_id,
            resource_type="azure_disk",
            region="eastus",
            name=name,
            state="Unattached",
            size_gb=size,
            created_at="2025-08-01T10:00:00Z",
            attributes={"sku": sku, "resource_group": "RG-DATA"},
            tags={"team": "data"},
        )
        az_disk_charge(disk_id, sku, size, tier, {"team": "data"})
        expected.append(
            Expected(
                "AZ-DISK-UNATTACHED", "azure", disk_id, "azure_disk", "eastus", [disk_id.lower()]
            )
        )

    pip_id = az_id("RG-NET", f"{network}/publicIPAddresses", "pip-old-gateway")
    azure_resource(
        resource_id=pip_id,
        resource_type="azure_public_ip",
        region="eastus",
        name="pip-old-gateway",
        state="unassociated",
        created_at="2025-04-04T10:00:00Z",
        attributes={"ip_configuration_id": None, "sku": "Standard"},
        tags={"team": "network"},
    )
    az_pip_charge(pip_id, {"team": "network"})
    expected.append(
        Expected(
            "AZ-PIP-UNASSOCIATED", "azure", pip_id, "azure_public_ip", "eastus", [pip_id.lower()]
        )
    )

    vm_id = az_id("RG-BATCH", f"{compute}/virtualMachines", "vm-batch-01")
    azure_resource(
        resource_id=vm_id,
        resource_type="azure_vm",
        region="eastus",
        name="vm-batch-01",
        state="stopped",
        created_at="2025-02-02T10:00:00Z",
        attributes={"vm_size": "Standard_D2s_v5", "resource_group": "RG-BATCH"},
        tags={"team": "batch"},
    )
    az_vm_charge(vm_id, "Standard_D2s_v5", {"team": "batch"})
    expected.append(
        Expected(
            "AZ-VM-STOPPED-NOT-DEALLOCATED", "azure", vm_id, "azure_vm", "eastus", [vm_id.lower()]
        )
    )

    snap_id = az_id("RG-DATA", f"{compute}/snapshots", "snap-disk-archive-2026")
    azure_resource(
        resource_id=snap_id,
        resource_type="azure_snapshot",
        region="eastus",
        name="snap-disk-archive-2026",
        state="Succeeded",
        size_gb=64,
        created_at=days_before_now(150),
        attributes={"source_disk_id": az_id("RG-DATA", f"{compute}/disks", "deleted-disk")},
        tags={"team": "data"},
    )
    charges.append(
        Charge(
            "azure",
            AZ_SUB,
            "eastus",
            "Storage",
            "Snapshots/LRS Snapshot",
            snap_id,
            q6(Decimal(64) / DAYS),
            "1 GB/Month",
            q6(SNAPSHOT_GB_MONTH * 64 / DAYS),
            {"team": "data"},
            meter_sub_category="Snapshots",
            meter_name="LRS Snapshot",
        )
    )
    expected.append(
        Expected("AZ-SNAPSHOT-OLD", "azure", snap_id, "azure_snapshot", "eastus", [snap_id.lower()])
    )

    # ---- Decoys ------------------------------------------------------------------------
    for name, size in [
        ("vm-web-01", "Standard_B2s"),
        ("vm-web-02", "Standard_B2s"),
        ("vm-api-01", "Standard_D4s_v5"),
    ]:
        vm = az_id("RG-APP", f"{compute}/virtualMachines", name)
        disk = az_id("RG-APP", f"{compute}/disks", f"{name}-osdisk")
        azure_resource(
            resource_id=vm,
            resource_type="azure_vm",
            region="eastus",
            name=name,
            state="running",
            created_at="2025-03-03T10:00:00Z",
            attributes={"vm_size": size, "resource_group": "RG-APP"},
            tags={"team": "app"},
        )
        azure_resource(
            resource_id=disk,
            resource_type="azure_disk",
            region="eastus",
            name=f"{name}-osdisk",
            state="Attached",
            attached_to=vm,
            size_gb=128,
            created_at="2025-03-03T10:00:00Z",
            attributes={"sku": "Premium_LRS", "resource_group": "RG-APP"},
            tags={"team": "app"},
        )
        az_vm_charge(vm, size, {"team": "app"})
        az_disk_charge(disk, "Premium_LRS", 128, "P10", {"team": "app"})
        decoys.append(f"`{name}`: running Azure VM")
        decoys.append(f"`{name}-osdisk`: disk attached to `{name}`")

    pip_used = az_id("RG-APP", f"{network}/publicIPAddresses", "pip-web-lb")
    azure_resource(
        resource_id=pip_used,
        resource_type="azure_public_ip",
        region="eastus",
        name="pip-web-lb",
        state="associated",
        created_at="2025-03-03T10:00:00Z",
        attributes={
            "ip_configuration_id": az_id(
                "RG-APP", f"{network}/loadBalancers", "lb-web/frontendIPConfigurations/fe"
            ),
            "sku": "Standard",
        },
        tags={"team": "app"},
    )
    az_pip_charge(pip_used, {"team": "app"})
    decoys.append("`pip-web-lb`: public IP associated with a load balancer")


# --------------------------------------------------------------------------- writers


def daily_lines(provider: str):
    """Yield (charge, usage_start, usage_end) for every day of every charge, in a stable order."""
    for charge in charges:
        if charge.provider != provider:
            continue
        for day in range(charge.first_day, DAYS):
            start = PERIOD_START + timedelta(days=day)
            yield charge, start, start + timedelta(days=1)


def aws_rows_sorted():
    return sorted(daily_lines("aws"), key=lambda r: (r[1], r[0].usage_type, r[0].resource_id or ""))


def csv_bytes(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode()


def write_cur2() -> None:
    header = [
        "identity_line_item_id",
        "bill_billing_period_start_date",
        "line_item_usage_start_date",
        "line_item_usage_end_date",
        "line_item_usage_account_id",
        "line_item_product_code",
        "line_item_usage_type",
        "line_item_operation",
        "line_item_resource_id",
        "product_region_code",
        "line_item_usage_amount",
        "pricing_unit",
        "line_item_unblended_cost",
        "line_item_currency_code",
        "line_item_line_item_type",
        "resource_tags",
    ]
    rows = []
    for n, (c, start, end) in enumerate(aws_rows_sorted(), 1):
        tags = json.dumps({f"user_{k}": v for k, v in c.tags.items()}, separators=(",", ":"))
        rows.append(
            [
                f"li-{n:06d}",
                "2026-11-01T00:00:00Z",
                iso(start),
                iso(end),
                c.account_id,
                c.service,
                c.usage_type,
                "",
                c.resource_id or "",
                c.region,
                str(c.quantity),
                c.unit,
                str(c.cost),
                "USD",
                c.charge_type,
                tags if c.tags else "",
            ]
        )
    raw = csv_bytes(header, rows)
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gz:
        gz.write(raw)
    (OUT / "aws_cur2_2026-11.csv.gz").write_bytes(buffer.getvalue())


def write_cur_legacy() -> None:
    tag_keys = sorted({k for c in charges if c.provider == "aws" for k in c.tags})
    header = [
        "identity/LineItemId",
        "lineItem/UsageStartDate",
        "lineItem/UsageEndDate",
        "lineItem/UsageAccountId",
        "lineItem/ProductCode",
        "lineItem/UsageType",
        "lineItem/ResourceId",
        "product/region",
        "lineItem/UsageAmount",
        "pricing/unit",
        "lineItem/UnblendedCost",
        "lineItem/CurrencyCode",
        "lineItem/LineItemType",
    ] + [f"resourceTags/user:{k}" for k in tag_keys]
    rows = []
    for n, (c, start, end) in enumerate(aws_rows_sorted(), 1):
        rows.append(
            [
                f"legacy-{n:06d}",
                iso(start),
                iso(end),
                c.account_id,
                c.service,
                c.usage_type,
                c.resource_id or "",
                c.region,
                str(c.quantity),
                c.unit,
                str(c.cost),
                "USD",
                c.charge_type,
            ]
            + [c.tags.get(k, "") for k in tag_keys]
        )
    (OUT / "aws_cur_legacy_2026-11.csv").write_bytes(csv_bytes(header, rows))


FOCUS_CATEGORY = {"Usage": "Usage", "Tax": "Tax", "Credit": "Credit"}


def focus_record(c: Charge, start: datetime, end: datetime, provider_name: str) -> dict:
    record = {
        "ProviderName": provider_name,
        "BillingAccountId": c.account_id,
        "SubAccountId": c.account_id,
        "ChargePeriodStart": iso(start),
        "ChargePeriodEnd": iso(end),
        "ChargeCategory": FOCUS_CATEGORY[c.charge_type],
        "ServiceName": c.service,
        "ChargeDescription": c.usage_type,
        "SkuPriceId": c.usage_type,
        "ResourceId": c.resource_id or "",
        "RegionId": c.region,
        "ConsumedQuantity": str(c.quantity),
        "ConsumedUnit": c.unit,
        "BilledCost": str(c.cost),
        "BillingCurrency": "USD",
        "Tags": json.dumps(c.tags, separators=(",", ":"), sort_keys=True) if c.tags else "",
    }
    if provider_name == "AWS":
        record["x_UsageType"] = c.usage_type
    return record


def write_aws_focus() -> None:
    records = [focus_record(c, s, e, "AWS") for c, s, e in aws_rows_sorted()]
    header = list(records[0])
    rows = [[r[h] for h in header] for r in records]
    (OUT / "aws_focus_2026-11.csv").write_bytes(csv_bytes(header, rows))


def azure_rows_sorted():
    return sorted(daily_lines("azure"), key=lambda r: (r[1], r[0].usage_type, r[0].resource_id))


def write_azure_export() -> None:
    header = [
        "SubscriptionId",
        "SubscriptionName",
        "Date",
        "MeterCategory",
        "MeterSubCategory",
        "MeterName",
        "ResourceId",
        "ResourceLocation",
        "Quantity",
        "UnitOfMeasure",
        "CostInBillingCurrency",
        "BillingCurrency",
        "ChargeType",
        "Tags",
    ]
    rows = []
    for c, start, _end in azure_rows_sorted():
        tags = ",".join(f'"{k}": "{v}"' for k, v in sorted(c.tags.items()))
        rows.append(
            [
                c.account_id,
                "Sample Production",
                start.strftime("%m/%d/%Y"),
                c.service,
                c.meter_sub_category,
                c.meter_name,
                c.resource_id,
                c.region,
                str(c.quantity),
                c.unit,
                str(c.cost),
                "USD",
                c.charge_type,
                tags,
            ]
        )
    (OUT / "azure_cost_export_2026-11.csv").write_bytes(csv_bytes(header, rows))


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")


def write_azure_focus() -> None:
    write_json(
        OUT / "azure_focus_2026-11.json",
        {"items": [focus_record(c, s, e, "Microsoft") for c, s, e in azure_rows_sorted()]},
    )


# The demo's "after the fix" step: the remediation script deleted these resources and
# stopped the idle instance. Uploading the next inventory resolves their findings as
# remediated, and their monthly cost counts as realized savings.
FIXED_DELETED = ("vol-0a1b2c3d4e5f60718", "eipalloc-0a11b22c33d44e55f", "snap-0a1a2b3c4d5e6f701")
FIXED_STOPPED = "i-0f1e2d3c4b5a69788"
AFTER_FIX_COLLECTED_AT = "2026-12-11T08:30:00Z"


def aws_resources_after_fix() -> list[dict]:
    """The AWS inventory after the remediation script ran for the four fixed findings."""
    after = []
    for resource in aws_resources:
        if resource["resource_id"] in FIXED_DELETED:
            continue
        if resource["resource_id"] == FIXED_STOPPED:
            attributes = {**resource["attributes"], "stopped_since": AFTER_FIX_COLLECTED_AT}
            resource = {**resource, "state": "stopped", "attributes": attributes}
        after.append(resource)
    return after


def write_inventories() -> None:
    for name, provider, account, resources, collected_at in [
        ("aws_inventory.json", "aws", AWS_ACCOUNT, aws_resources, COLLECTED_AT),
        ("azure_inventory.json", "azure", AZ_SUB, azure_resources, COLLECTED_AT),
        (
            "aws_inventory_after_fix.json",
            "aws",
            AWS_ACCOUNT,
            aws_resources_after_fix(),
            AFTER_FIX_COLLECTED_AT,
        ),
    ]:
        write_json(
            OUT / name,
            {
                "schema_version": "1.0",
                "provider": provider,
                "account_id": account,
                "collected_at": collected_at,
                "resources": resources,
            },
        )


# --------------------------------------------------------------------------- expectations


def expected_cost(e: Expected) -> tuple[Decimal, str, str]:
    """Return (monthly_cost, cost_source, basis) with the design 8.4 arithmetic."""
    if e.cost_keys is None:
        assert e.estimate is not None
        return e.estimate.quantize(CENT, rounding=ROUND_HALF_UP), "estimate", ""
    total = Decimal(0)
    first, last = None, None
    for c, start, end in daily_lines(e.provider):
        if c.charge_type != "Usage" or c.resource_id is None:
            continue
        key = c.resource_id.lower() if e.provider == "azure" else c.resource_id
        key = key.rsplit("/", 1)[-1] if key.startswith("arn:aws:ec2:") else key
        if key.count(".") == 3 and key.replace(".", "").isdigit():
            key = f"ip:{key}"
        if key not in e.cost_keys:
            continue
        total += c.cost
        first = start if first is None else min(first, start)
        last = end if last is None else max(last, end)
    assert first is not None and last is not None, e.resource_id
    days = min(Decimal((last - first).days), Decimal(DAYS))
    monthly = (total * 30 / days).quantize(CENT, rounding=ROUND_HALF_UP)
    return monthly, "billing", f"{total} over {days} days"


def severity(cost: Decimal) -> str:
    return "high" if cost >= 100 else "medium" if cost >= 20 else "low"


def write_expected() -> None:
    lines = [
        "# Expected findings for the sample dataset",
        "",
        "Generated by `scripts/generate_samples.py` (seed 42). Do not edit by hand.",
        "",
        "The golden test loads the demo seed files (`aws_cur2_2026-11.csv.gz`,",
        "`azure_cost_export_2026-11.csv`, `aws_inventory.json`, `azure_inventory.json`), runs",
        "one analysis with the clock pinned to 2026-12-11T09:00:00Z and default thresholds,",
        "and compares the result with the table below: the same rule, resource, monthly cost,",
        "cost source, and severity for every finding, and no other findings. Every finding is",
        "`open`.",
        "",
        "<!-- expected-findings:start -->",
        "| # | Rule | Provider | Resource ID | Region | Monthly cost (USD) "
        "| Cost source | Severity |",
        "|---|---|---|---|---|---|---|---|",
    ]
    total = Decimal(0)
    for n, e in enumerate(expected, 1):
        cost, source, _ = expected_cost(e)
        total += cost
        lines.append(
            f"| {n} | {e.rule_id} | {e.provider} | `{e.resource_id}` | {e.region} | {cost} "
            f"| {source} | {severity(cost)} |"
        )
    lines += [
        "<!-- expected-findings:end -->",
        "",
        f"Total: **{len(expected)} findings, {total} USD per month** "
        f"({(total * 12).quantize(CENT)} USD per year).",
        "",
        "## Notes",
        "",
    ]
    for e in expected:
        if e.note:
            lines.append(f"* `{e.resource_id}` ({e.rule_id}): {e.note}.")
    fixed = [e for e in expected if e.resource_id in (*FIXED_DELETED, FIXED_STOPPED)]
    saved = sum((expected_cost(e)[0] for e in fixed), Decimal(0))
    lines += [
        "",
        "## After the fix",
        "",
        "`aws_inventory_after_fix.json` is the AWS inventory after the remediation script ran",
        "for four findings: it deleted three resources and stopped the idle instance. Upload",
        "it after the demo seed. The golden test checks that these findings resolve as",
        "`remediated` and that the others stay open:",
        "",
        "<!-- after-fix:start -->",
        "| Rule | Resource ID | Monthly cost (USD) | Fix |",
        "|---|---|---|---|",
        *[
            f"| {e.rule_id} | `{e.resource_id}` | {expected_cost(e)[0]} "
            f"| {'stopped' if e.resource_id == FIXED_STOPPED else 'deleted'} |"
            for e in fixed
        ],
        "<!-- after-fix:end -->",
        "",
        f"Result: **{len(expected) - len(fixed)} open findings, {total - saved} USD per month** "
        f"of waste, and **{saved} USD per month** of realized savings.",
        "",
        "## Decoys: these must produce no finding",
        "",
        *[f"* {d}" for d in decoys],
        "",
        "## Lines that never count as waste",
        "",
        "* One `Tax` line (12.34 USD) and one `Credit` line (-5.00 USD) in each AWS billing file.",
        "",
    ]
    (OUT / "EXPECTED_FINDINGS.md").write_text("\n".join(lines))


def main() -> None:
    OUT.mkdir(exist_ok=True)
    build_aws()
    build_azure()
    write_cur2()
    write_cur_legacy()
    write_aws_focus()
    write_azure_export()
    write_azure_focus()
    write_inventories()
    write_expected()
    for path in sorted(OUT.iterdir()):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size:>8} bytes")


if __name__ == "__main__":
    main()
