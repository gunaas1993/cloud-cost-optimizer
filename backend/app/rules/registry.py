"""The list of rule instances. A rule is enabled unless CCO_RULES_DISABLED lists its ID."""

from collections.abc import Iterable

from app.rules.aws import (
    EbsUnattachedRule,
    Ec2IdleRule,
    Ec2StoppedRule,
    EipIdleRule,
    ElbIdleRule,
    NatIdleRule,
    SnapshotOrphanedRule,
)
from app.rules.azure import (
    AzDiskUnattachedRule,
    AzPublicIpUnassociatedRule,
    AzSnapshotOldRule,
    AzVmStoppedRule,
)
from app.rules.base import FindingDraft, Rule
from app.rules.context import RuleContext

RULES: list[Rule] = [
    EbsUnattachedRule(),
    EipIdleRule(),
    Ec2IdleRule(),
    Ec2StoppedRule(),
    SnapshotOrphanedRule(),
    ElbIdleRule(),
    NatIdleRule(),
    AzDiskUnattachedRule(),
    AzPublicIpUnassociatedRule(),
    AzVmStoppedRule(),
    AzSnapshotOldRule(),
]


def get_rule(rule_id: str) -> Rule | None:
    """The rule with this ID, or None."""
    return next((r for r in RULES if r.id == rule_id), None)


def enabled_rules(disabled: Iterable[str], rules: Iterable[Rule] | None = None) -> list[Rule]:
    """The rules (all of RULES by default) whose IDs are not in `disabled`."""
    off = set(disabled)
    return [r for r in (RULES if rules is None else rules) if r.id not in off]


def evaluate_all(ctx: RuleContext, rules: Iterable[Rule] | None = None) -> list[FindingDraft]:
    """Run every enabled rule. If two drafts share a fingerprint, keep the first."""
    drafts: dict[str, FindingDraft] = {}
    for rule in enabled_rules(ctx.thresholds.rules_disabled, rules):
        for draft in rule.evaluate(ctx):
            drafts.setdefault(draft.fingerprint, draft)
    return list(drafts.values())
