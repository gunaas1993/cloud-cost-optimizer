"""The scanner's IAM policy is read-only and matches the calls the scanner makes (T6.3)."""

import json
from pathlib import Path

from app.scanners.aws import collect
from tests.unit.test_aws_scanner import NOW, REGION, aws, build_account  # noqa: F401

POLICY = (
    Path(__file__).resolve().parents[3]
    / "infra"
    / "terraform"
    / "policies"
    / "scanner-readonly.json"
)
READ_ONLY = ("Describe", "Get", "List")
# botocore names services in events by service ID; IAM uses its own prefixes.
IAM_PREFIX = {
    "ec2": "ec2",
    "elastic-load-balancing-v2": "elasticloadbalancing",
    "cloudwatch": "cloudwatch",
    "sts": "sts",
}


def actions() -> set[str]:
    statements = json.loads(POLICY.read_text())["Statement"]
    return {action for s in statements for action in s["Action"]}


def test_every_action_is_read_only():
    statements = json.loads(POLICY.read_text())["Statement"]
    assert all(s["Effect"] == "Allow" for s in statements)
    for action in actions():
        assert "*" not in action, action
        assert action.split(":", 1)[1].startswith(READ_ONLY), f"{action} is not read-only"


def test_the_scanner_only_reads_and_the_policy_allows_exactly_its_calls(aws):  # noqa: F811
    build_account(aws)
    ec2 = aws.client("ec2")
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnets = [
        ec2.create_subnet(VpcId=vpc, CidrBlock=f"10.0.{i}.0/24", AvailabilityZone=f"{REGION}{z}")[
            "Subnet"
        ]["SubnetId"]
        for i, z in enumerate("ab")
    ]
    elbv2 = aws.client("elbv2")
    arn = elbv2.create_load_balancer(Name="web", Subnets=subnets, Type="application")[
        "LoadBalancers"
    ][0]["LoadBalancerArn"]
    group = elbv2.create_target_group(Name="web", Protocol="HTTP", Port=80, VpcId=vpc)
    elbv2.create_listener(
        LoadBalancerArn=arn,
        Protocol="HTTP",
        Port=80,
        DefaultActions=[
            {"Type": "forward", "TargetGroupArn": group["TargetGroups"][0]["TargetGroupArn"]}
        ],
    )

    calls: set[str] = set()
    # Every API call the scanner's clients make, as "before-call.<service>.<Operation>".
    aws.events.register("before-call.*.*", lambda event_name, **_: calls.add(event_name))
    collect([REGION], now=NOW, session=aws)

    made = set()
    for name in calls:
        _, service, operation = name.split(".")
        assert operation.startswith(READ_ONLY), f"{service}:{operation} is not read-only"
        made.add(f"{IAM_PREFIX[service]}:{operation}")
    assert made == actions()
