"""Resource key normalization (design section 7.3).

Billing files and inventories name the same resource in different ways. Both are
converted to one `resource_key`, so costs and inventory rows can be matched.
"""

import ipaddress

ELB_ARN_PREFIX = "arn:aws:elasticloadbalancing:"


def resource_key(raw: str | None) -> str | None:
    """The key that matches billing rows to inventory rows for one resource (design 7.3).

    Load balancer ARNs stay whole, other ARNs become their last part, Azure IDs are
    lowercased, and IPv4 addresses become `ip:<address>`. Blank input gives None.
    """
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None
    if value.startswith(ELB_ARN_PREFIX):
        # Load balancer IDs are only unique as full ARNs.
        return value
    if value.startswith("arn:"):
        return value.rsplit("/", 1)[-1] if "/" in value else value.rsplit(":", 1)[-1]
    if value.lower().startswith("/subscriptions/"):
        # Azure resource IDs are not case-sensitive.
        return value.lower()
    if _is_ipv4(value):
        return f"ip:{value}"
    return value


def elastic_ip_key(public_ip: str | None) -> str | None:
    """The alternate key under which billing may name an Elastic IP (assumption A2)."""
    return f"ip:{public_ip.strip()}" if public_ip and _is_ipv4(public_ip.strip()) else None


def _is_ipv4(value: str) -> bool:
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        return False
    return True
