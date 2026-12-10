"""Remediation generation (design section 9.5). Generated per request; never stored or run."""

from app.models import Finding
from app.remediation.base import Remediation
from app.remediation.templates.aws import TEMPLATES as AWS_TEMPLATES
from app.remediation.templates.azure import AZURE_TYPES
from app.remediation.templates.azure import TEMPLATES as AZURE_TEMPLATES
from app.remediation.validators import is_public_ipv4, validate
from app.schemas import RemediationOut, StepOut

TEMPLATES = {**AWS_TEMPLATES, **AZURE_TEMPLATES}


def _blocked(finding: Finding, reason: str, risk: str = "high", reversible: bool = False):
    return RemediationOut(
        finding_id=finding.id,
        rule_id=finding.rule_id,
        risk=risk,
        reversible=reversible,
        blocked=True,
        blocked_reason=reason,
        steps=[],
        rollback=None,
        notes=[],
    )


def blocked_reason(finding: Finding) -> str | None:
    template = TEMPLATES.get(finding.rule_id)
    if template is None:
        return f"no remediation template for rule {finding.rule_id}"
    if finding.rule_id == "AWS-EIP-IDLE" and is_public_ipv4(finding.resource_id):
        return (
            "resource_id is an IP address, not an allocation ID. Scan the account first "
            "so CCO knows the allocation ID."
        )
    for kind, attribute, label in template.checks:
        reason = validate(kind, getattr(finding, attribute), field=label)
        if reason:
            return reason
    if finding.rule_id in AZURE_TYPES:
        marker, what = AZURE_TYPES[finding.rule_id]
        if marker not in finding.resource_id:
            return f"resource_id is not {what}"
    return None


def generate(finding: Finding) -> RemediationOut:
    template = TEMPLATES.get(finding.rule_id)
    reason = blocked_reason(finding)
    if reason is not None:
        if template is None:
            return _blocked(finding, reason)
        return _blocked(finding, reason, template.risk, template.reversible)
    remediation: Remediation = template.build(finding)  # type: ignore[operator]
    return RemediationOut(
        finding_id=finding.id,
        rule_id=finding.rule_id,
        risk=remediation.risk,
        reversible=remediation.reversible,
        blocked=False,
        blocked_reason=None,
        steps=[
            StepOut(
                order=n,
                kind=s.kind,
                description=s.description,
                cli=s.cli,
                expect=s.expect,
                cli_dry_run=s.cli_dry_run,
                sdk=s.sdk,
            )
            for n, s in enumerate(remediation.steps, start=1)
        ],
        rollback=remediation.rollback,
        notes=list(remediation.notes),
    )
