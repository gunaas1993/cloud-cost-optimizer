"""Remediation templates (T3.2). Snapshot files store the exact output for one finding per rule."""

import json
import os
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import Finding
from app.remediation.generator import generate

ROOT = Path(__file__).resolve().parents[3]
SNAPSHOTS = Path(__file__).parent / "snapshots"
AZ = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/RG-DATA/providers"
ALB = "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/app/staging-web/50dc6c495c0c9188"


def finding(
    rule_id, resource_id, region="us-east-1", fid=42, evidence=None, provider="aws", cost="8.00"
):
    return Finding(
        id=fid,
        rule_id=rule_id,
        provider=provider,
        resource_id=resource_id,
        region=region,
        resource_key=resource_id.lower() if provider == "azure" else resource_id,
        account_id="111111111111",
        resource_type="x",
        title="t",
        category="c",
        severity="low",
        confidence="high",
        monthly_cost=Decimal(cost),
        cost_source="billing",
        evidence=evidence or [],
        recommended_action="a",
        fingerprint="f",
        status="open",
    )


CASES = {
    "AWS-EBS-UNATTACHED": finding("AWS-EBS-UNATTACHED", "vol-0a1b2c3d4e5f60718"),
    "AWS-EIP-IDLE": finding("AWS-EIP-IDLE", "eipalloc-0a11b22c33d44e55f"),
    "AWS-EC2-IDLE": finding(
        "AWS-EC2-IDLE",
        "i-0f1e2d3c4b5a69788",
        evidence=[
            {"label": "CPU average", "value": "1.2%"},
            {"label": "CPU maximum", "value": "6.0%"},
            {"label": "Days of data", "value": "14"},
        ],
    ),
    "AWS-EC2-STOPPED": finding(
        "AWS-EC2-STOPPED",
        "i-0a9b8c7d6e5f40312",
        evidence=[{"label": "Volumes kept after termination", "value": "vol-0c7d6e5f4a3b21908"}],
    ),
    "AWS-SNAPSHOT-ORPHANED": finding("AWS-SNAPSHOT-ORPHANED", "snap-0a1a2b3c4d5e6f701"),
    "AWS-ELB-IDLE": finding(
        "AWS-ELB-IDLE", ALB, evidence=[{"label": "Healthy targets", "value": "0"}]
    ),
    "AWS-NAT-IDLE": finding("AWS-NAT-IDLE", "nat-0a1b2c3d4e5f67890"),
    "AZ-DISK-UNATTACHED": finding(
        "AZ-DISK-UNATTACHED",
        f"{AZ}/Microsoft.Compute/disks/data-disk-old-01",
        "eastus",
        provider="azure",
    ),
    "AZ-PIP-UNASSOCIATED": finding(
        "AZ-PIP-UNASSOCIATED",
        f"{AZ}/Microsoft.Network/publicIPAddresses/pip-old-gateway",
        "eastus",
        provider="azure",
    ),
    "AZ-VM-STOPPED-NOT-DEALLOCATED": finding(
        "AZ-VM-STOPPED-NOT-DEALLOCATED",
        f"{AZ}/Microsoft.Compute/virtualMachines/vm-batch-01",
        "eastus",
        provider="azure",
    ),
    "AZ-SNAPSHOT-OLD": finding(
        "AZ-SNAPSHOT-OLD",
        f"{AZ}/Microsoft.Compute/snapshots/snap-disk-archive-2026",
        "eastus",
        provider="azure",
    ),
}


def design_json(heading: str) -> dict:
    text = (ROOT / "specs" / "02-design.md").read_text()
    section = text.split(heading, 1)[1]
    return json.loads(re.search(r"```json\n(.*?)\n```", section, re.S).group(1))


def test_ebs_output_equals_the_json_in_design_9_1():
    out = generate(CASES["AWS-EBS-UNATTACHED"]).model_dump(mode="json")
    assert out == design_json("### 9.1 Output shape")


def test_blocked_output_equals_the_json_in_design_18_6():
    tampered = finding("AWS-EBS-UNATTACHED", "vol-0a1b2c3d; rm -rf /")
    out = generate(tampered).model_dump(mode="json")
    assert out == design_json("**When validation fails.**")


@pytest.mark.parametrize("rule_id", sorted(CASES))
def test_snapshot_per_rule(rule_id):
    out = generate(CASES[rule_id]).model_dump(mode="json")
    path = SNAPSHOTS / f"{rule_id}.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1" or not path.exists():
        path.write_text(json.dumps(out, indent=2) + "\n")
    assert out == json.loads(path.read_text())
    assert out["blocked"] is False
    kinds = [s["kind"] for s in out["steps"]]
    assert kinds[0] == "precheck" and "action" in kinds and kinds[-1] == "verify"
    assert [s["order"] for s in out["steps"]] == list(range(1, len(kinds) + 1))
    for step in out["steps"]:
        if out["rule_id"].startswith("AWS-"):
            assert "--region us-east-1" in step["cli"]
        if step["kind"] == "action" and out["rule_id"].startswith("AWS-"):
            assert step["sdk"]
    assert out["risk"] in {"low", "medium", "high"}
    has_backup = "backup" in kinds
    assert (out["rollback"] is not None) == (has_backup or out["reversible"])


def test_ec2_actions_have_dry_run_and_dry_run_sdk():
    for rule_id in (
        "AWS-EBS-UNATTACHED",
        "AWS-EIP-IDLE",
        "AWS-EC2-IDLE",
        "AWS-EC2-STOPPED",
        "AWS-SNAPSHOT-ORPHANED",
        "AWS-NAT-IDLE",
    ):
        action = next(s for s in generate(CASES[rule_id]).steps if s.kind == "action")
        assert action.cli_dry_run == action.cli + " --dry-run"
        assert "DryRun=True" in action.sdk


def test_notes_repeat_scan_facts():
    assert any("1.2%" in n and "6.0%" in n for n in generate(CASES["AWS-EC2-IDLE"]).notes)
    assert any("vol-0c7d6e5f4a3b21908" in n for n in generate(CASES["AWS-EC2-STOPPED"]).notes)
    assert any("0 healthy targets" in n for n in generate(CASES["AWS-ELB-IDLE"]).notes)
    assert any("AWS-EIP-IDLE" in n for n in generate(CASES["AWS-NAT-IDLE"]).notes)


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (
            finding("AWS-EBS-UNATTACHED", "vol-0a1b2c3d4e5f60718", region="us-east-1 && curl x"),
            "region does not match the AWS region pattern",
        ),
        (
            finding("AWS-EBS-UNATTACHED", "vol-0a1b2c3d4e5f60718", region=None),
            "region does not match the AWS region pattern",
        ),
        (
            finding("AWS-EIP-IDLE", "52.4.200.17"),
            "resource_id is an IP address, not an allocation ID. Scan the account first so CCO "
            "knows the allocation ID.",
        ),
        (
            finding("AWS-EC2-IDLE", "i-$(id)"),
            "resource_id does not match the EC2 instance ID pattern",
        ),
        (
            finding("AZ-DISK-UNATTACHED", f"{AZ}/Microsoft.Compute/disks/x'y", provider="azure"),
            "resource_id does not match the Azure managed disk ID pattern",
        ),
        (
            finding("AZ-DISK-UNATTACHED", f"{AZ}/Microsoft.Compute/snapshots/s1", provider="azure"),
            "resource_id does not match the Azure managed disk ID pattern",
        ),
        (finding("AWS-UNKNOWN", "vol-0a1b2c3d"), "no remediation template for rule AWS-UNKNOWN"),
    ],
)
def test_blocked_cases(record, reason):
    out = generate(record)
    assert out.blocked is True
    assert out.blocked_reason == reason
    assert out.steps == []
    assert out.rollback is None


def test_azure_backup_name_is_cut_to_80_characters():
    long_name = "d" * 80
    out = generate(
        finding("AZ-DISK-UNATTACHED", f"{AZ}/Microsoft.Compute/disks/{long_name}", provider="azure")
    )
    backup = next(s for s in out.steps if s.kind == "backup")
    assert f"-n cco-backup-{'d' * 69} " in backup.cli
