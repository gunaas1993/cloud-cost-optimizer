import pytest

from app.ingest.keys import resource_key

AZURE_DISK = (
    "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/RG-Prod"
    "/providers/Microsoft.Compute/disks/Disk1"
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Plain AWS IDs stay unchanged (design 7.3, row 1)
        ("vol-0a1b2c3d4e5f60718", "vol-0a1b2c3d4e5f60718"),
        ("i-0c3d4e5f607182930", "i-0c3d4e5f607182930"),
        ("snap-0abc1234def567890", "snap-0abc1234def567890"),
        ("eipalloc-0abc1234def567890", "eipalloc-0abc1234def567890"),
        ("nat-0abc1234def567890", "nat-0abc1234def567890"),
        # EC2 ARNs give the text after the last slash (rows 2 and 3)
        ("arn:aws:ec2:us-east-1:111111111111:snapshot/snap-0abc", "snap-0abc"),
        ("arn:aws:ec2:us-east-1:111111111111:volume/vol-0abc", "vol-0abc"),
        ("arn:aws:ec2:us-east-1::snapshot/snap-0abc", "snap-0abc"),
        # Load balancer ARNs stay whole (row 4)
        (
            "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/app/web/50dc6c495c0c9188",
            "arn:aws:elasticloadbalancing:us-east-1:111111111111:loadbalancer/app/web/50dc6c495c0c9188",
        ),
        # Public IPv4 addresses get the ip: prefix (row 5)
        ("54.12.0.10", "ip:54.12.0.10"),
        # Azure IDs are lowercased (row 6)
        (AZURE_DISK, AZURE_DISK.lower()),
        # Whitespace and empty values
        ("  vol-0abc  ", "vol-0abc"),
        ("", None),
        ("   ", None),
        (None, None),
        # Not an IPv4 address: unchanged
        ("999.1.1.1", "999.1.1.1"),
    ],
)
def test_resource_key(raw, expected):
    assert resource_key(raw) == expected


def test_elastic_ip_alternate_key():
    from app.ingest.keys import elastic_ip_key

    assert elastic_ip_key("54.12.0.10") == "ip:54.12.0.10"
    assert elastic_ip_key(None) is None
    assert elastic_ip_key("not-an-ip") is None
