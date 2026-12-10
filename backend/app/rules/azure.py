"""Azure rules (rules catalog in requirements section 7)."""

from collections.abc import Iterable

from app.rules.base import Evidence, FindingDraft
from app.rules.context import RuleContext
from app.rules.helpers import days_between


class AzDiskUnattachedRule:
    id = "AZ-DISK-UNATTACHED"
    provider = "azure"
    resource_type = "azure_disk"
    title = "Unattached managed disk"
    description = "A managed disk with diskState Unattached. Azure bills it every month."
    needs = "inventory"
    category = "unattached_storage"
    confidence = "high"
    recommended_action = "Snapshot, then delete the disk"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("azure_disk"):
            if (r.state or "").lower() != "unattached":
                continue
            sku = r.attributes.get("sku", "unknown")
            yield FindingDraft(
                rule_id=self.id,
                provider="azure",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Unattached {sku} disk, {r.size_gb} GB",
                category="unattached_storage",
                confidence="high",
                evidence=[
                    Evidence("Disk state", r.state or "Unattached"),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("SKU", sku),
                    Evidence("Resource group", str(r.attributes.get("resource_group", ""))),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={"sku": sku, "size_gb": r.size_gb},
            )


class AzPublicIpUnassociatedRule:
    id = "AZ-PIP-UNASSOCIATED"
    provider = "azure"
    resource_type = "azure_public_ip"
    title = "Unassociated public IP"
    description = "A public IP address with no IP configuration. Azure bills it by the hour."
    needs = "inventory"
    category = "unused_network"
    confidence = "high"
    recommended_action = "Delete the public IP"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("azure_public_ip"):
            if r.attributes.get("ip_configuration_id") or r.state == "associated":
                continue
            yield FindingDraft(
                rule_id=self.id,
                provider="azure",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Unassociated public IP {r.name or r.resource_id}",
                category="unused_network",
                confidence="high",
                evidence=[
                    Evidence("IP configuration", "none"),
                    Evidence("SKU", str(r.attributes.get("sku", "unknown"))),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={},
            )


class AzVmStoppedRule:
    id = "AZ-VM-STOPPED-NOT-DEALLOCATED"
    provider = "azure"
    resource_type = "azure_vm"
    title = "VM stopped but not deallocated"
    description = (
        "A virtual machine whose power state is stopped but not deallocated. "
        "Azure still bills compute in this state."
    )
    needs = "inventory"
    category = "idle_compute"
    confidence = "high"
    recommended_action = "Deallocate the VM"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("azure_vm"):
            if (r.state or "").lower() != "stopped":
                continue
            size = r.attributes.get("vm_size", "unknown")
            yield FindingDraft(
                rule_id=self.id,
                provider="azure",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"{size} VM stopped but still allocated",
                category="idle_compute",
                confidence="high",
                evidence=[
                    Evidence("Power state", "stopped (not deallocated)"),
                    Evidence("VM size", size),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={"vm_size": size},
            )


class AzSnapshotOldRule:
    id = "AZ-SNAPSHOT-OLD"
    provider = "azure"
    resource_type = "azure_snapshot"
    title = "Old orphaned snapshot"
    description = "A snapshot older than the age threshold whose source disk no longer exists."
    needs = "inventory"
    category = "stale_backup"
    confidence = "medium"
    recommended_action = "Delete the snapshot"
    thresholds = ("snapshot_age_days",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        live_disks = {d.resource_key for d in ctx.resources("azure_disk")}
        for r in ctx.resources("azure_snapshot"):
            if r.created_at is None:
                continue
            age = days_between(r.created_at, ctx.now)
            if age <= ctx.thresholds.snapshot_age_days:
                continue
            source = str(r.attributes.get("source_disk_id") or "")
            if source and source.lower() in live_disks:
                continue
            yield FindingDraft(
                rule_id=self.id,
                provider="azure",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Snapshot {r.size_gb} GB, {age} days old, source disk gone",
                category="stale_backup",
                confidence="medium",
                evidence=[
                    Evidence("Age", f"{age} days"),
                    Evidence("Source disk", f"{source or 'unknown'} (no longer exists)"),
                    Evidence("Size", f"{r.size_gb} GB"),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={"size_gb": r.size_gb},
            )
