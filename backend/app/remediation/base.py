"""Building blocks for remediation templates (design sections 9.1 and 18.6)."""

from dataclasses import dataclass, field
from shlex import quote
from typing import Literal

StepKind = Literal["precheck", "backup", "action", "verify"]


@dataclass(frozen=True)
class Step:
    kind: StepKind
    description: str
    cli: str
    expect: str | None = None
    cli_dry_run: str | None = None
    sdk: str | None = None


@dataclass(frozen=True)
class Remediation:
    risk: Literal["low", "medium", "high"]
    reversible: bool
    steps: list[Step]
    rollback: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Template:
    """One recipe per rule. `checks` lists (validator kind, attribute, field label)."""

    build: object  # Callable[[FindingRecord], Remediation]
    risk: Literal["low", "medium", "high"]
    reversible: bool
    checks: tuple[tuple[str, str, str], ...]
    backup_kind: str | None = None  # "snapshot" or "image": shown in the plan script


def boto3_snippet(service: str, region: str, call: str) -> str:
    return f"import boto3\n{service} = boto3.client({service!r}, region_name={region!r})\n{call}"


def boto3_ec2(region: str, call: str) -> str:
    return boto3_snippet("ec2", region, call)


__all__ = ["Remediation", "Step", "Template", "boto3_ec2", "boto3_snippet", "quote"]
