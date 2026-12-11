import pytest

from app.remediation.validators import is_public_ipv4, validate

AZ = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/RG-DATA/providers/Microsoft.Compute/disks/data-disk-old-01"
ALB = "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/app/staging-web/50dc6c495c0c9188"


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("aws_region", "us-east-1"),
        ("aws_region", "eu-north-1"),
        ("aws_region", "us-gov-west-1"),
        ("ebs_volume", "vol-0a1b2c3d4e5f60718"),
        ("ebs_volume", "vol-0a1b2c3d"),
        ("ec2_instance", "i-0f1e2d3c4b5a69788"),
        ("ebs_snapshot", "snap-0a1a2b3c4d5e6f701"),
        ("eip_allocation", "eipalloc-0a11b22c33d44e55f"),
        ("nat_gateway", "nat-0a1b2c3d4e5f67890"),
        ("load_balancer_arn", ALB),
        ("load_balancer_arn", ALB.replace("/app/", "/net/")),
        ("azure_disk_id", AZ),
        ("azure_snapshot_id", AZ.replace("/disks/", "/snapshots/")),
        ("azure_vm_id", AZ.replace("/disks/", "/virtualMachines/")),
        ("azure_public_ip_id", AZ.replace("Compute/disks", "Network/publicIPAddresses")),
    ],
)
def test_valid_identifiers(kind, value):
    assert validate(kind, value) is None


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        # The injection cases listed in design 9.2
        ("ebs_volume", "vol-1; rm -rf /"),
        ("ebs_volume", "vol-$(whoami)"),
        ("ebs_volume", "vol-`id`"),
        ("ebs_volume", "vol-0a1b2c3d\n"),
        ("aws_region", "us-east-1 && curl x"),
        ("azure_disk_id", AZ.replace("RG-DATA", "RG'DATA")),
        ("azure_disk_id", AZ + "'; rm -rf /"),
        # Other malformed values
        ("ebs_volume", "vol-0A1B2C3D"),
        ("ebs_volume", "vol-0a1b2c3d4"),  # 9 hex characters: neither 8 nor 17
        ("ebs_volume", " vol-0a1b2c3d"),
        ("ebs_volume", ""),
        ("ebs_volume", None),
        ("ec2_instance", "vol-0a1b2c3d"),
        ("aws_region", "US-EAST-1"),
        ("aws_region", "us-east-1\n"),
        ("load_balancer_arn", ALB + " --force"),
        ("load_balancer_arn", ALB.replace("/app/", "/gwy/")),
        ("azure_disk_id", AZ.replace("Microsoft.Compute", "Microsoft.Storage")),
        ("azure_disk_id", AZ.replace("/disks/", "/snapshots/")),  # right shape, wrong type
        ("azure_vm_id", AZ),
        ("aws_region", "us-east-\u0661"),  # an Arabic-Indic digit is not \\d here
        ("ebs_volume", "vol-0a1b2c3d4e5f6071\u0668"),
        ("azure_disk_id", AZ + "\n"),
    ],
)
def test_malicious_or_malformed_identifiers_are_blocked(kind, value):
    reason = validate(kind, value)
    assert reason is not None
    assert "does not match" in reason


def test_reasons_name_the_field_not_the_value():
    assert validate("ebs_volume", "vol-1; rm -rf /") == (
        "resource_id does not match the EBS volume ID pattern"
    )
    assert validate("aws_region", "x", field="region") == (
        "region does not match the AWS region pattern"
    )


@pytest.mark.parametrize(
    ("value", "public"),
    [
        ("54.12.0.10", True),
        ("10.0.0.1", False),
        ("192.168.1.1", False),
        ("127.0.0.1", False),
        ("not-an-ip", False),
        (None, False),
        ("54.12.0.10\n", False),
    ],
)
def test_public_ipv4(value, public):
    assert is_public_ipv4(value) is public
