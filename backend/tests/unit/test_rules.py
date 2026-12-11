from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.config import Settings
from app.ingest.records import ResourceRecord
from app.rules.base import Evidence, FindingDraft
from app.rules.context import CostEntry, CostIndex, RuleContext, RuleThresholds, eip_alternate_keys
from app.rules.registry import RULES, enabled_rules, evaluate_all, get_rule

NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)
ACCOUNT = "111111111111"


def res(resource_type, rid, state=None, provider="aws", **fields):
    key = rid.lower() if provider == "azure" else rid
    return ResourceRecord(
        provider=provider,
        account_id=ACCOUNT,
        resource_key=key,
        resource_id=rid,
        resource_type=resource_type,
        region="us-east-1",
        state=state,
        **fields,
    )


def cost(key, usage_type, quantity="0", amount="1.00"):
    return CostEntry(
        ACCOUNT,
        "us-east-1",
        key,
        usage_type,
        Decimal(amount),
        Decimal(quantity),
        NOW - timedelta(days=30),
        NOW,
    )


def ctx(resources=(), costs=(), known=None, **thresholds):
    by_type: dict[str, list] = {}
    for r in resources:
        by_type.setdefault(r.resource_type, []).append(r)
    keys = known if known is not None else {r.resource_key for r in resources}
    return RuleContext(
        by_type,
        set(keys) | eip_alternate_keys(resources),
        CostIndex(30, list(costs)),
        NOW,
        RuleThresholds(**thresholds),
    )


def run(rule_id, context):
    return list(get_rule(rule_id).evaluate(context))


# ---------------------------------------------------------------- framework (T2.1)


class FakeRule:
    id = "FAKE-RULE"
    provider = "aws"
    resource_type = "ebs_volume"
    title = "Fake"
    description = "Fake rule"
    needs = "inventory"
    category = "unattached_storage"
    confidence = "low"
    recommended_action = "none"
    thresholds = ()

    def evaluate(self, context):
        for r in context.resources("ebs_volume"):
            yield FindingDraft(
                "FAKE-RULE",
                "aws",
                r.account_id,
                r.region,
                r.resource_key,
                r.resource_id,
                r.resource_type,
                None,
                "t",
                "unattached_storage",
                "low",
                [Evidence("a", "b")],
                "none",
            )


def test_registry_returns_a_registered_rule_and_skips_disabled_ones():
    rules = [FakeRule()]
    context = ctx([res("ebs_volume", "vol-1", "in-use")])
    assert [d.rule_id for d in evaluate_all(context, rules)] == ["FAKE-RULE"]
    disabled = ctx([res("ebs_volume", "vol-1")], rules_disabled=("FAKE-RULE",))
    assert evaluate_all(disabled, rules) == []
    assert [r.id for r in enabled_rules(["FAKE-RULE"], rules)] == []


def test_duplicate_fingerprints_keep_the_first_draft():
    class Twice(FakeRule):
        def evaluate(self, context):
            first = list(super().evaluate(context))
            yield from first + first

    assert len(evaluate_all(ctx([res("ebs_volume", "vol-1")]), [Twice()])) == 1


def test_every_rule_is_registered_with_metadata():
    assert len({r.id for r in RULES}) == 11
    for rule in RULES:
        assert rule.needs in {"inventory", "billing", "either"}
        assert rule.category and rule.confidence and rule.recommended_action
        assert all(name in RuleThresholds().params() for name in rule.thresholds)
    assert get_rule("NOPE") is None


def test_thresholds_from_settings(monkeypatch):
    monkeypatch.setenv("CCO_RULE_EC2_IDLE_CPU_AVG_PCT", "50")
    monkeypatch.setenv("CCO_RULES_DISABLED", "AWS-NAT-IDLE,AWS-ELB-IDLE")
    t = RuleThresholds.from_settings(Settings())
    assert t.ec2_idle_cpu_avg_pct == 50
    assert t.rules_disabled == ("AWS-NAT-IDLE", "AWS-ELB-IDLE")
    params = t.params()
    assert params["ec2_idle_cpu_avg_pct"] == 50
    assert isinstance(params["ec2_idle_cpu_avg_pct"], int)
    assert params["rules_disabled"] == ["AWS-NAT-IDLE", "AWS-ELB-IDLE"]


def test_default_params_match_design_6_4():
    assert RuleThresholds().params() == {
        "billing_window_days": 30,
        "ec2_idle_cpu_avg_pct": 5,
        "ec2_idle_cpu_max_pct": 15,
        "ec2_idle_lookback_days": 14,
        "ec2_idle_min_days": 7,
        "ec2_stopped_days": 30,
        "snapshot_age_days": 90,
        "elb_idle_lcu_max": 1,
        "nat_idle_gb_max": 1,
        "rules_disabled": [],
    }


# ---------------------------------------------------------------- AWS rules (T2.3 to T2.5)


def test_ebs_unattached_matches_design_18_4():
    volume = res(
        "ebs_volume",
        "vol-0a1b2c3d4e5f60718",
        "available",
        name="old-build-cache",
        size_gb=100,
        attributes={"volume_type": "gp3", "iops": 3000},
    )
    attached = res("ebs_volume", "vol-0b2c3d4e5f6071829", "in-use", size_gb=50)
    drafts = run("AWS-EBS-UNATTACHED", ctx([volume, attached]))
    assert drafts == [
        FindingDraft(
            rule_id="AWS-EBS-UNATTACHED",
            provider="aws",
            account_id=ACCOUNT,
            region="us-east-1",
            resource_key="vol-0a1b2c3d4e5f60718",
            resource_id="vol-0a1b2c3d4e5f60718",
            resource_type="ebs_volume",
            resource_name="old-build-cache",
            title="Unattached gp3 volume, 100 GB",
            category="unattached_storage",
            confidence="high",
            evidence=[
                Evidence("State", "available"),
                Evidence("Size", "100 GB"),
                Evidence("Volume type", "gp3"),
            ],
            recommended_action="Snapshot, then delete the volume",
            estimate_inputs={"volume_type": "gp3", "size_gb": 100},
        )
    ]
    assert drafts[0].fingerprint == "aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED"


def eip(rid, state, ip, association=None):
    return res(
        "elastic_ip",
        rid,
        state,
        attributes={"allocation_id": rid, "public_ip": ip, "association_id": association},
    )


def test_eip_inventory_branch():
    drafts = run(
        "AWS-EIP-IDLE",
        ctx(
            [
                eip("eipalloc-1", "unassociated", "1.2.3.4"),
                eip("eipalloc-2", "associated", "1.2.3.5", "eipassoc-1"),
            ]
        ),
    )
    assert [d.resource_id for d in drafts] == ["eipalloc-1"]
    assert drafts[0].estimate_inputs == {"public_ip": "1.2.3.4"}


def test_eip_billing_branch_skips_known_keys_and_alternates():
    resources = [eip("eipalloc-1", "associated", "54.12.0.10", "eipassoc-1")]
    costs = [
        cost("ip:54.12.0.10", "EUW1-PublicIPv4:IdleAddress", "24"),  # known through the alternate
        cost("eipalloc-1", "USE1-PublicIPv4:IdleAddress", "24"),  # known directly
        cost("ip:52.4.200.17", "USE1-PublicIPv4:IdleAddress", "720"),  # unknown: finding
        cost("eipalloc-9", "USE1-PublicIPv4:InUseAddress", "720"),  # not idle
    ]
    drafts = run("AWS-EIP-IDLE", ctx(resources, costs))
    assert [(d.resource_key, d.resource_id) for d in drafts] == [("ip:52.4.200.17", "52.4.200.17")]
    assert drafts[0].resource_type == "elastic_ip"
    assert drafts[0].estimate_inputs == {"public_ip": "52.4.200.17"}


def instance(rid="i-1", state="running", avg=1.2, peak=6.0, days=14, **attrs):
    return res(
        "ec2_instance",
        rid,
        state,
        attributes={"instance_type": "m5.xlarge", **attrs},
        metrics={"cpu_avg_pct": avg, "cpu_max_pct": peak, "metric_days": days},
    )


@pytest.mark.parametrize(
    ("avg", "peak", "days", "state", "found"),
    [
        (1.2, 6.0, 14, "running", True),
        (4.99, 14.99, 7, "running", True),  # just under each threshold, exactly the minimum days
        (5.0, 6.0, 14, "running", False),  # average at the threshold
        (1.0, 15.0, 14, "running", False),  # maximum at the threshold
        (1.0, 6.0, 6, "running", False),  # too few days of data
        (1.0, 6.0, 14, "stopped", False),
        (None, None, 0, "running", False),  # no data, no finding
    ],
)
def test_ec2_idle(avg, peak, days, state, found):
    drafts = run("AWS-EC2-IDLE", ctx([instance(state=state, avg=avg, peak=peak, days=days)]))
    assert bool(drafts) is found
    if found:
        assert drafts[0].estimate_inputs == {"instance_type": "m5.xlarge"}
        assert drafts[0].title == "Idle m5.xlarge instance"


def test_ec2_idle_respects_loosened_thresholds():
    context = ctx(
        [instance(avg=30, peak=90, days=0)],
        ec2_idle_cpu_avg_pct=50,
        ec2_idle_cpu_max_pct=100,
        ec2_idle_min_days=0,
    )
    assert run("AWS-EC2-IDLE", context) == []  # zero days of data is still no data
    context = ctx(
        [instance(avg=30, peak=90, days=1)],
        ec2_idle_cpu_avg_pct=50,
        ec2_idle_cpu_max_pct=100,
        ec2_idle_min_days=0,
    )
    assert len(run("AWS-EC2-IDLE", context)) == 1


def stopped(days_ago, volumes=("vol-9",), kept=()):
    return res(
        "ec2_instance",
        "i-2",
        "stopped",
        attributes={
            "instance_type": "t3.large",
            "stopped_since": (NOW - timedelta(days=days_ago)).isoformat(),
            "attached_volume_ids": list(volumes),
            "kept_volume_ids": list(kept),
        },
    )


@pytest.mark.parametrize(
    ("days_ago", "volumes", "kept", "found"),
    [
        (45, ["vol-9"], [], True),
        (31, ["vol-9"], [], True),
        (30, ["vol-9"], [], False),  # not more than 30 days
        (45, [], [], False),  # no volumes are billed
        (45, ["vol-9"], ["vol-9"], False),  # the only volume survives termination
        (45, ["vol-9", "vol-8"], ["vol-8"], True),  # one volume kept, one deleted
    ],
)
def test_ec2_stopped(days_ago, volumes, kept, found):
    volume = res("ebs_volume", "vol-9", "in-use", size_gb=200, attributes={"volume_type": "gp3"})
    drafts = run("AWS-EC2-STOPPED", ctx([stopped(days_ago, volumes, kept), volume]))
    assert bool(drafts) is found
    if found:
        assert drafts[0].estimate_inputs == {
            "volume_ids": ["vol-9"],
            "volumes": [{"volume_type": "gp3", "size_gb": 200}],
        }


def test_ec2_stopped_without_a_date_is_skipped():
    r = res("ec2_instance", "i-3", "stopped", attributes={"attached_volume_ids": ["vol-1"]})
    assert run("AWS-EC2-STOPPED", ctx([r])) == []


def snapshot(rid, days_old, source="vol-gone", used_by=()):
    return res(
        "ebs_snapshot",
        rid,
        "completed",
        size_gb=100,
        created_at=NOW - timedelta(days=days_old),
        attributes={"source_volume_id": source, "used_by_ami_ids": list(used_by)},
    )


def test_snapshot_orphaned():
    resources = [
        snapshot("snap-old", 120),
        snapshot("snap-edge", 91),
        snapshot("snap-90", 90),  # not older than 90 days
        snapshot("snap-live-source", 200, source="vol-live"),
        snapshot("snap-ami-attr", 200, used_by=["ami-1"]),
        snapshot("snap-ami-list", 200),
        res("ebs_volume", "vol-live", "in-use"),
        res("ami", "ami-1", "available", attributes={"snapshot_ids": ["snap-ami-list"]}),
        res("ebs_snapshot", "snap-no-date", "completed"),
    ]
    drafts = run("AWS-SNAPSHOT-ORPHANED", ctx(resources))
    assert sorted(d.resource_id for d in drafts) == ["snap-edge", "snap-old"]


def test_snapshot_age_threshold_can_be_zero():
    assert (
        len(run("AWS-SNAPSHOT-ORPHANED", ctx([snapshot("snap-new", 1)], snapshot_age_days=0))) == 1
    )
    minutes_old = snapshot("snap-minutes", 20 / (24 * 60))  # 20 minutes old
    assert len(run("AWS-SNAPSHOT-ORPHANED", ctx([minutes_old], snapshot_age_days=0))) == 1


ALB = "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/app/web/50dc6c495c0c9188"


def test_elb_idle_inventory_branch():
    idle = res(
        "load_balancer",
        ALB,
        "active",
        name="web",
        attributes={"type": "application", "healthy_target_count": 0},
    )
    busy = res(
        "load_balancer",
        ALB + "x",
        "active",
        attributes={"type": "application", "healthy_target_count": 2},
    )
    gateway = res(
        "load_balancer",
        ALB.replace("/app/", "/gwy/"),
        "active",
        attributes={"type": "gateway", "healthy_target_count": 0},
    )
    untyped = res("load_balancer", ALB + "y", "active", attributes={"healthy_target_count": 0})
    drafts = run("AWS-ELB-IDLE", ctx([idle, busy, gateway, untyped]))
    assert sorted(d.resource_id for d in drafts) == [ALB, ALB + "y"]  # no type means application


def test_elb_idle_billing_branch():
    other = ALB.replace("web", "api")
    costs = [
        cost(ALB, "USE1-LoadBalancerUsage", "720"),
        cost(ALB, "USE1-LCUUsage", "0.5"),  # below 1 LCU: idle
        cost(other, "USE1-LoadBalancerUsage", "720"),
        cost(other, "USE1-LCUUsage", "1"),  # at the threshold: not idle
    ]
    drafts = run("AWS-ELB-IDLE", ctx([], costs))
    assert [d.resource_key for d in drafts] == [ALB]
    assert drafts[0].resource_name == "web"
    known = run("AWS-ELB-IDLE", ctx([], costs, known={ALB}))
    assert known == []


def test_elb_billing_branch_skips_gateway_and_classic_load_balancers():
    gateway = ALB.replace("/app/", "/gwy/")
    classic = "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/old-web"
    costs = [cost(key, "USE1-LoadBalancerUsage", "720") for key in (gateway, classic)]
    assert run("AWS-ELB-IDLE", ctx([], costs)) == []


def test_nat_idle():
    costs = [
        cost("nat-1", "USE1-NatGateway-Hours", "720"),
        cost("nat-1", "USE1-NatGateway-Bytes", "0.2"),
        cost("nat-2", "USE1-NatGateway-Hours", "720"),
        cost("nat-2", "USE1-NatGateway-Bytes", "1"),  # at the threshold: not idle
        cost("nat-3", "USE1-NatGateway-Hours", "720"),  # no data at all: idle
    ]
    drafts = run("AWS-NAT-IDLE", ctx([], costs))
    assert sorted(d.resource_id for d in drafts) == ["nat-1", "nat-3"]
    assert drafts[0].title == "NAT gateway processed 0.20 GB in 30 days"


# ---------------------------------------------------------------- Azure rules (T2.6)

SUB = "/subscriptions/S/resourceGroups/RG/providers/Microsoft.Compute"


def test_azure_disk_unattached():
    resources = [
        res(
            "azure_disk",
            f"{SUB}/disks/A",
            "Unattached",
            provider="azure",
            size_gb=128,
            attributes={"sku": "StandardSSD_LRS"},
        ),
        res("azure_disk", f"{SUB}/disks/B", "Attached", provider="azure"),
        res("azure_disk", f"{SUB}/disks/C", "Reserved", provider="azure"),
    ]
    drafts = run("AZ-DISK-UNATTACHED", ctx(resources))
    assert [d.resource_key for d in drafts] == [f"{SUB}/disks/A".lower()]
    assert drafts[0].estimate_inputs == {"sku": "StandardSSD_LRS", "size_gb": 128}


def test_azure_public_ip_unassociated():
    resources = [
        res(
            "azure_public_ip",
            "pip-1",
            "unassociated",
            provider="azure",
            attributes={"ip_configuration_id": None},
        ),
        res(
            "azure_public_ip",
            "pip-2",
            "associated",
            provider="azure",
            attributes={"ip_configuration_id": "cfg"},
        ),
    ]
    assert [d.resource_id for d in run("AZ-PIP-UNASSOCIATED", ctx(resources))] == ["pip-1"]


def test_azure_vm_stopped_not_deallocated():
    resources = [
        res(
            "azure_vm",
            "vm-1",
            "stopped",
            provider="azure",
            attributes={"vm_size": "Standard_D2s_v5"},
        ),
        res("azure_vm", "vm-2", "deallocated", provider="azure"),
        res("azure_vm", "vm-3", "running", provider="azure"),
    ]
    drafts = run("AZ-VM-STOPPED-NOT-DEALLOCATED", ctx(resources))
    assert [d.resource_id for d in drafts] == ["vm-1"]


def test_azure_snapshot_old():
    def snap(name, days, source):
        return res(
            "azure_snapshot",
            f"{SUB}/snapshots/{name}",
            "Succeeded",
            provider="azure",
            size_gb=64,
            created_at=NOW - timedelta(days=days),
            attributes={"source_disk_id": source},
        )

    resources = [
        snap("old", 150, f"{SUB}/disks/Gone"),
        snap("recent", 30, f"{SUB}/disks/Gone"),
        snap("live", 150, f"{SUB}/DISKS/LIVE"),  # Azure IDs ignore case
        res("azure_disk", f"{SUB}/disks/live", "Attached", provider="azure"),
    ]
    drafts = run("AZ-SNAPSHOT-OLD", ctx(resources))
    assert [d.resource_name for d in drafts] == [None]
    assert drafts[0].resource_id.endswith("/old")
