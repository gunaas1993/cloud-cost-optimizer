"""Building blocks for remediation templates (design sections 9.1 and 18.6)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from shlex import quote
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from app.models import Finding

StepKind = Literal["precheck", "backup", "action", "verify"]
Risk = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Step:
    """One command in a fix. `expect` is the output a precheck must print to go on."""

    kind: StepKind
    description: str
    cli: str
    expect: str | None = None
    cli_dry_run: str | None = None
    sdk: str | None = None


@dataclass(frozen=True)
class Remediation:
    """The commands that fix one finding, with rollback text and notes."""

    steps: list[Step]
    rollback: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Template:
    """One recipe per rule, and the only place its risk and reversibility are declared.

    `checks` pairs a validator kind with the finding attribute it must match; the
    attribute name is also the field named in a blocked reason.
    """

    build: Callable[["Finding"], Remediation]
    risk: Risk
    reversible: bool
    checks: tuple[tuple[str, str], ...]
    backup_kind: str | None = None  # "snapshot" or "image": shown in the plan script


def boto3_snippet(service: str, region: str, call: str) -> str:
    """A Python snippet that makes one boto3 call in a region."""
    return f"import boto3\n{service} = boto3.client({service!r}, region_name={region!r})\n{call}"


def boto3_ec2(region: str, call: str) -> str:
    """A Python snippet that makes one EC2 call in a region."""
    return boto3_snippet("ec2", region, call)


__all__ = ["Remediation", "Risk", "Step", "Template", "boto3_ec2", "boto3_snippet", "quote"]
