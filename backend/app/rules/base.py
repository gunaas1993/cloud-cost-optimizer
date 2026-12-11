"""Rule interfaces (design section 8.1). Rules are pure functions over a RuleContext."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from app.ingest.records import ResourceRecord
    from app.rules.context import RuleContext

Category = Literal[
    "unattached_storage", "idle_compute", "unused_network", "stale_backup", "idle_load_balancer"
]
Confidence = Literal["high", "medium", "low"]
Needs = Literal["inventory", "billing", "either"]
CostSource = Literal["billing", "estimate", "unknown"]
Severity = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class Evidence:
    """One fact shown with a finding, as a label and a value."""

    label: str
    value: str


@dataclass(frozen=True)
class FindingDraft:
    """What a rule found about one resource, before pricing and storage."""

    rule_id: str
    provider: str
    account_id: str
    region: str | None
    resource_key: str
    resource_id: str
    resource_type: str
    resource_name: str | None
    title: str
    category: Category
    confidence: Confidence
    evidence: list[Evidence]
    recommended_action: str
    estimate_inputs: dict[str, Any] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        """The stable identity of a finding across runs: provider, account, resource, rule."""
        return f"{self.provider}:{self.account_id}:{self.resource_key}:{self.rule_id}"


class Rule(Protocol):
    """A detection rule. Its fixed fields describe it in GET /rules and on every finding."""

    id: str
    provider: str
    resource_type: str
    title: str
    description: str
    needs: Needs
    category: Category
    confidence: Confidence
    recommended_action: str
    thresholds: tuple[str, ...]  # thresholds shown with this rule in GET /rules

    def evaluate(self, ctx: "RuleContext") -> Iterable[FindingDraft]:
        """Yield one draft for each resource this rule finds wasteful."""
        ...


def draft_from(
    rule: Rule,
    r: "ResourceRecord",
    *,
    title: str,
    evidence: list[Evidence],
    estimate_inputs: dict[str, Any] | None = None,
) -> FindingDraft:
    """A draft for one inventory resource, with the rule's fixed fields filled in."""
    return FindingDraft(
        rule_id=rule.id,
        provider=rule.provider,
        account_id=r.account_id,
        region=r.region,
        resource_key=r.resource_key,
        resource_id=r.resource_id,
        resource_type=r.resource_type,
        resource_name=r.name,
        title=title,
        category=rule.category,
        confidence=rule.confidence,
        evidence=evidence,
        recommended_action=rule.recommended_action,
        estimate_inputs=estimate_inputs or {},
    )


def billing_draft(
    rule: Rule,
    *,
    account_id: str,
    region: str | None,
    resource_key: str,
    resource_id: str,
    title: str,
    evidence: list[Evidence],
    resource_name: str | None = None,
    estimate_inputs: dict[str, Any] | None = None,
) -> FindingDraft:
    """A draft for a resource known only from billing rows, of the rule's resource type."""
    return FindingDraft(
        rule_id=rule.id,
        provider=rule.provider,
        account_id=account_id,
        region=region,
        resource_key=resource_key,
        resource_id=resource_id,
        resource_type=rule.resource_type,
        resource_name=resource_name,
        title=title,
        category=rule.category,
        confidence=rule.confidence,
        evidence=evidence,
        recommended_action=rule.recommended_action,
        estimate_inputs=estimate_inputs or {},
    )
