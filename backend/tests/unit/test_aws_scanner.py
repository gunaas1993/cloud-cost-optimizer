"""The read-only AWS scanner (T6.1) against moto's fake AWS."""

from datetime import UTC, datetime, timedelta

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, NoCredentialsError
from moto import mock_aws

from app.scanners.aws import ScanError, _summarize, aws_errors, collect

REGION = "us-east-1"
ACCOUNT = "111111111111"
NOW = datetime(2026, 12, 11, 9, 5, tzinfo=UTC)


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("MOTO_ACCOUNT_ID", ACCOUNT)
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        yield boto3.Session(region_name=REGION)


def by_type(records, resource_type):
    return {r.resource_id: r for r in records if r.resource_type == resource_type}


def build_account(session):
    """One of each resource type, with known idle and in-use cases."""
    ec2 = session.client("ec2")
    image_id = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    idle_volume = ec2.create_volume(
        AvailabilityZone=f"{REGION}a",
        Size=100,
        VolumeType="gp3",
        Iops=3000,
        TagSpecifications=[
            {
                "ResourceType": "volume",
                "Tags": [
                    {"Key": "Name", "Value": "old-build-cache"},
                    {"Key": "team", "Value": "ci"},
                ],
            }
        ],
    )["VolumeId"]
    running = ec2.run_instances(ImageId=image_id, MinCount=1, MaxCount=1, InstanceType="m5.xlarge")[
        "Instances"
    ][0]["InstanceId"]
    stopped = ec2.run_instances(ImageId=image_id, MinCount=1, MaxCount=1, InstanceType="t3.micro")[
        "Instances"
    ][0]["InstanceId"]
    ec2.stop_instances(InstanceIds=[stopped])
    used_volume = ec2.create_volume(AvailabilityZone=f"{REGION}a", Size=20)["VolumeId"]
    ec2.attach_volume(VolumeId=used_volume, InstanceId=running, Device="/dev/sdf")
    idle_ip = ec2.allocate_address(Domain="vpc")
    used_ip = ec2.allocate_address(Domain="vpc")
    ec2.associate_address(AllocationId=used_ip["AllocationId"], InstanceId=running)
    snapshot = ec2.create_snapshot(VolumeId=idle_volume)["SnapshotId"]
    ami = ec2.create_image(InstanceId=running, Name="golden")["ImageId"]
    return {
        "idle_volume": idle_volume,
        "used_volume": used_volume,
        "running": running,
        "stopped": stopped,
        "idle_ip": idle_ip,
        "used_ip": used_ip,
        "snapshot": snapshot,
        "ami": ami,
    }


def test_collects_every_resource_type_in_the_inventory_shape(aws):
    ids = build_account(aws)
    result = collect([REGION], now=NOW, session=aws)
    assert result.account_id == ACCOUNT

    volume = by_type(result.records, "ebs_volume")[ids["idle_volume"]]
    assert (volume.state, volume.size_gb, volume.attached_to, volume.name) == (
        "available",
        100,
        None,
        "old-build-cache",
    )
    assert volume.attributes == {"volume_type": "gp3", "iops": 3000}
    assert volume.tags == {"Name": "old-build-cache", "team": "ci"}
    assert (volume.provider, volume.account_id, volume.region) == ("aws", ACCOUNT, REGION)
    assert volume.resource_key == ids["idle_volume"]
    assert by_type(result.records, "ebs_volume")[ids["used_volume"]].attached_to == ids["running"]

    ips = by_type(result.records, "elastic_ip")
    idle_ip = ips[ids["idle_ip"]["AllocationId"]]
    assert idle_ip.state == "unassociated"
    assert idle_ip.attributes["public_ip"] == ids["idle_ip"]["PublicIp"]
    assert ips[ids["used_ip"]["AllocationId"]].state == "associated"

    instances = by_type(result.records, "ec2_instance")
    assert instances[ids["running"]].state == "running"
    assert instances[ids["running"]].attributes["instance_type"] == "m5.xlarge"
    assert ids["used_volume"] in instances[ids["running"]].attributes["attached_volume_ids"]
    assert ids["used_volume"] in instances[ids["running"]].attributes["kept_volume_ids"]
    stopped = instances[ids["stopped"]]
    assert stopped.state == "stopped"
    assert stopped.attributes["stopped_since"].endswith("Z")

    snapshot = by_type(result.records, "ebs_snapshot")[ids["snapshot"]]
    assert snapshot.attributes["source_volume_id"] == ids["idle_volume"]
    ami = by_type(result.records, "ami")[ids["ami"]]
    assert ami.state == "available"
    for snapshot_id in ami.attributes["snapshot_ids"]:
        assert (
            ids["ami"]
            in by_type(result.records, "ebs_snapshot")[snapshot_id].attributes["used_by_ami_ids"]
        )


def test_load_balancer_counts_healthy_targets(aws):
    ec2 = aws.client("ec2")
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnets = [
        ec2.create_subnet(
            VpcId=vpc, CidrBlock=f"10.0.{i}.0/24", AvailabilityZone=f"{REGION}{zone}"
        )["Subnet"]["SubnetId"]
        for i, zone in enumerate("ab")
    ]
    elbv2 = aws.client("elbv2")
    arn = elbv2.create_load_balancer(Name="staging-web", Subnets=subnets, Type="application")[
        "LoadBalancers"
    ][0]["LoadBalancerArn"]
    group = elbv2.create_target_group(Name="web", Protocol="HTTP", Port=80, VpcId=vpc)[
        "TargetGroups"
    ][0]
    elbv2.create_listener(
        LoadBalancerArn=arn,
        Protocol="HTTP",
        Port=80,
        DefaultActions=[{"Type": "forward", "TargetGroupArn": group["TargetGroupArn"]}],
    )
    gateway = elbv2.create_load_balancer(Name="inspection", Subnets=subnets, Type="gateway")[
        "LoadBalancers"
    ][0]["LoadBalancerArn"]
    result = collect([REGION], now=NOW, session=aws)
    load_balancers = by_type(result.records, "load_balancer")
    lb = load_balancers[arn]
    assert lb.name == "staging-web"
    assert lb.attributes == {"type": "application", "healthy_target_count": 0, "arn": arn}
    assert gateway not in load_balancers  # the ELB rule covers ALB and NLB only (R2.3)


def test_nat_gateway_is_collected(aws):
    ec2 = aws.client("ec2")
    vpc = ec2.create_vpc(CidrBlock="10.1.0.0/16")["Vpc"]["VpcId"]
    subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.1.0.0/24")["Subnet"]["SubnetId"]
    allocation = ec2.allocate_address(Domain="vpc")["AllocationId"]
    nat = ec2.create_nat_gateway(SubnetId=subnet, AllocationId=allocation)["NatGateway"][
        "NatGatewayId"
    ]
    record = by_type(collect([REGION], now=NOW, session=aws).records, "nat_gateway")[nat]
    assert record.attributes == {"allocation_ids": [allocation]}


def test_cpu_metrics_come_from_cloudwatch(aws):
    ec2 = aws.client("ec2")
    image_id = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    instance = ec2.run_instances(ImageId=image_id, MinCount=1, MaxCount=1)["Instances"][0][
        "InstanceId"
    ]
    cloudwatch = aws.client("cloudwatch")
    for hours_ago, value in [(2, 1.0), (3, 3.0), (26, 2.0)]:
        cloudwatch.put_metric_data(
            Namespace="AWS/EC2",
            MetricData=[
                {
                    "MetricName": "CPUUtilization",
                    "Dimensions": [{"Name": "InstanceId", "Value": instance}],
                    "Timestamp": NOW - timedelta(hours=hours_ago),
                    "Value": value,
                }
            ],
        )
    metrics = by_type(collect([REGION], now=NOW, session=aws).records, "ec2_instance")[
        instance
    ].metrics
    assert metrics["cpu_avg_pct"] == 2.0
    assert metrics["cpu_max_pct"] == 3.0
    assert metrics["metric_days"] == 2


def test_instances_without_metric_data_have_no_metrics(aws):
    ec2 = aws.client("ec2")
    image_id = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    instance = ec2.run_instances(ImageId=image_id, MinCount=1, MaxCount=1)["Instances"][0][
        "InstanceId"
    ]
    assert (
        by_type(collect([REGION], now=NOW, session=aws).records, "ec2_instance")[instance].metrics
        == {}
    )


def test_summarize_network_and_nat_bytes():
    day = datetime(2026, 12, 10, tzinfo=UTC)
    metrics = _summarize(
        {
            "cpu": [(day, 4.0), (day + timedelta(days=1), 6.0)],
            "netin": [(day, 1000.0)],
            "netout": [(day, 3000.0)],
            "natsrc": [(day, 5.0)],
            "natdst": [(day, 7.0)],
        }
    )
    assert metrics == {
        "cpu_avg_pct": 5.0,
        "cpu_max_pct": 6.0,
        "metric_days": 2,
        "network_bytes_per_day": 2000,
        "bytes_processed_window": 12,
    }
    assert _summarize({}) == {}


def client_error(code, operation="DescribeVolumes"):
    return ClientError({"Error": {"Code": code, "Message": "nope"}}, operation)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            client_error("UnauthorizedOperation"),
            "AccessDenied: ec2:DescribeVolumes in eu-north-1. Add it to the CCO read-only policy.",
        ),
        (
            client_error("AccessDeniedException"),
            "AccessDenied: ec2:DescribeVolumes in eu-north-1. Add it to the CCO read-only policy.",
        ),
        (
            client_error("ExpiredToken"),
            "The AWS credentials are not valid or have expired. Sign in again.",
        ),
        (
            client_error("InvalidClientTokenId"),
            "The AWS credentials are not valid or have expired. Sign in again.",
        ),
        (client_error("Throttling"), "Throttling from ec2:DescribeVolumes in eu-north-1: nope"),
        (NoCredentialsError(), "No usable AWS credentials."),
        (
            EndpointConnectionError(endpoint_url="https://ec2.eu-north-1.amazonaws.com"),
            "Cannot reach the AWS ec2 endpoint in eu-north-1.",
        ),
    ],
)
def test_aws_errors_name_what_to_fix(error, message):
    with pytest.raises(ScanError) as raised, aws_errors("ec2", "DescribeVolumes", "eu-north-1"):
        raise error
    assert str(raised.value).startswith(message)


def test_the_aws_login_credential_provider_can_load():
    """`aws login` profiles (constitution 8.2) use botocore's login provider, which needs the CRT."""
    from botocore.compat import HAS_CRT

    assert HAS_CRT, "install boto3[crt], or `aws login` profiles fail with MissingDependency"


def test_missing_permission_mid_scan_stops_with_its_name(aws, monkeypatch):
    real_client = aws.client

    def client(service, **kwargs):
        made = real_client(service, **kwargs)
        if service == "elbv2":

            def denied(*_args, **_kwargs):
                raise client_error("AccessDenied", "DescribeLoadBalancers")

            monkeypatch.setattr(
                made, "get_paginator", lambda _name: type("P", (), {"paginate": denied})()
            )
        return made

    monkeypatch.setattr(aws, "client", client)
    with pytest.raises(
        ScanError, match=r"^AccessDenied: elasticloadbalancing:DescribeLoadBalancers in us-east-1\."
    ):
        collect([REGION], now=NOW, session=aws)
