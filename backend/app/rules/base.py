"""Rule interfaces (design section 8.1). Rules are pure functions over a RuleContext."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from app.rules.context import RuleContext

Category = Literal[
    "unattached_storage", "idle_compute", "unused_network", "stale_backup", "idle_load_balancer"
]
Confidence = Literal["high", "medium", "low"]
Needs = Literal["inventory", "billing", "either"]


@dataclass(frozen=True)
class Evidence:
    label: str
    value: str


@dataclass(frozen=True)
class FindingDraft:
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
        return f"{self.provider}:{self.account_id}:{self.resource_key}:{self.rule_id}"


class Rule(Protocol):
    id: str
    provider: str
    resource_type: str
    title: str
    description: str
    needs: Needs
    category: Category
    confidence: Confidence
    recommended_action: str
    thresholds: tuple[str, ...]  # names in RuleThresholds that this rule reads

    def evaluate(self, ctx: "RuleContext") -> Iterable[FindingDraft]: ...
