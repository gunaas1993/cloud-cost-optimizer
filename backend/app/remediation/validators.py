"""Identifier patterns (design section 9.2).

Every value that goes into a generated command must match its pattern exactly.
`re.fullmatch` is used, because `$` alone would accept a trailing newline.
"""

import ipaddress
import re

# re.ASCII keeps \d and \w to ASCII, so look-alike Unicode digits and letters never match.
_ID_SUFFIX = r"[0-9a-f]{8}([0-9a-f]{9})?"


def _azure(namespace: str, kind: str) -> re.Pattern[str]:
    """The pattern of one Azure resource type's ID."""
    return re.compile(
        r"/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[-\w.()]{1,90}"
        rf"/providers/Microsoft\.{namespace}/{kind}/[-\w.]{{1,80}}",
        re.ASCII,
    )


PATTERNS: dict[str, tuple[re.Pattern[str], str]] = {
    "aws_region": (re.compile(r"[a-z]{2}(-gov)?-[a-z]+-\d", re.ASCII), "AWS region"),
    "ebs_volume": (re.compile(rf"vol-{_ID_SUFFIX}", re.ASCII), "EBS volume ID"),
    "ec2_instance": (re.compile(rf"i-{_ID_SUFFIX}", re.ASCII), "EC2 instance ID"),
    "ebs_snapshot": (re.compile(rf"snap-{_ID_SUFFIX}", re.ASCII), "EBS snapshot ID"),
    "eip_allocation": (
        re.compile(rf"eipalloc-{_ID_SUFFIX}", re.ASCII),
        "Elastic IP allocation ID",
    ),
    "nat_gateway": (re.compile(rf"nat-{_ID_SUFFIX}", re.ASCII), "NAT gateway ID"),
    "load_balancer_arn": (
        re.compile(
            r"arn:aws(-[a-z]+)?:elasticloadbalancing:[a-z0-9-]+:\d{12}:"
            r"loadbalancer/(app|net)/[A-Za-z0-9-]{1,32}/[0-9a-f]{16}",
            re.ASCII,
        ),
        "load balancer ARN",
    ),
    "azure_disk_id": (_azure("Compute", "disks"), "Azure managed disk ID"),
    "azure_snapshot_id": (_azure("Compute", "snapshots"), "Azure snapshot ID"),
    "azure_vm_id": (_azure("Compute", "virtualMachines"), "Azure virtual machine ID"),
    "azure_public_ip_id": (_azure("Network", "publicIPAddresses"), "Azure public IP ID"),
}


def validate(kind: str, value: str | None, field: str = "resource_id") -> str | None:
    """Return None when the value matches, otherwise a reason that names the field."""
    pattern, label = PATTERNS[kind]
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        return f"{field} does not match the {label} pattern"
    return None


def is_public_ipv4(value: str | None) -> bool:
    """True for a public IPv4 address, which billing uses instead of an allocation ID."""
    if not isinstance(value, str):
        return False
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return address.is_global
