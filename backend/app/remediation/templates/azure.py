"""Azure CLI recipes, one per rule (design section 9.3). Every value is validated first."""

from shlex import quote

from app.models import Finding as FindingRecord
from app.remediation.base import Remediation, Step, Template


def _group_and_name(resource_id: str) -> tuple[str, str]:
    """The resource group and name in a validated Azure resource ID."""
    parts = resource_id.split("/")
    return parts[4], parts[-1]  # validated: /subscriptions/<s>/resourceGroups/<rg>/.../<name>


def disk_unattached(f: FindingRecord) -> Remediation:
    """Snapshot, then delete an unattached managed disk."""
    rid = quote(f.resource_id)
    group, name = _group_and_name(f.resource_id)
    backup = quote(f"cco-backup-{name}"[:80])
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the disk is still unattached",
                cli=f"az disk show --ids {rid} --query diskState -o tsv",
                expect="Unattached",
            ),
            Step(
                "backup",
                "Snapshot the disk so it can be restored",
                cli=f"az snapshot create -g {quote(group)} -n {backup} --source {rid}",
            ),
            Step("action", "Delete the disk", cli=f"az disk delete --ids {rid} --yes"),
            Step(
                "verify",
                "Wait until the disk is deleted",
                cli=f"az disk wait --ids {rid} --deleted",
            ),
        ],
        rollback=(
            f"Create a disk from the backup snapshot: az disk create -g {quote(group)} "
            f"-n {quote(name)} --source {backup}"
        ),
        notes=["The backup snapshot is billed per GB-month. Delete it when you no longer need it."],
    )


def public_ip_unassociated(f: FindingRecord) -> Remediation:
    """Delete a public IP that has no IP configuration."""
    rid = quote(f.resource_id)
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the public IP has no IP configuration (prints nothing)",
                cli=f"az network public-ip show --ids {rid} --query ipConfiguration.id -o tsv",
                expect="",
            ),
            Step("action", "Delete the public IP", cli=f"az network public-ip delete --ids {rid}"),
            Step(
                "verify",
                "Wait until the public IP is deleted",
                cli=f"az network public-ip wait --ids {rid} --deleted",
            ),
        ],
        notes=["A deleted static address cannot be reclaimed."],
    )


def vm_stopped(f: FindingRecord) -> Remediation:
    """Deallocate a VM that is stopped but still allocated."""
    rid = quote(f.resource_id)
    query = quote("instanceView.statuses[1].code")
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the VM is stopped but still allocated",
                cli=f"az vm get-instance-view --ids {rid} --query {query} -o tsv",
                expect="PowerState/stopped",
            ),
            Step("action", "Deallocate the VM", cli=f"az vm deallocate --ids {rid}"),
            Step(
                "verify",
                "Confirm the VM is deallocated (prints PowerState/deallocated)",
                cli=f"az vm get-instance-view --ids {rid} --query {query} -o tsv",
            ),
        ],
        rollback=f"Start it again: az vm start --ids {rid}",
        notes=[
            "Deallocating releases the compute charge. Disks are still billed.",
            "A dynamic public IP address is released when the VM is deallocated.",
        ],
    )


def snapshot_old(f: FindingRecord) -> Remediation:
    """Delete an old snapshot whose source disk is gone."""
    rid = quote(f.resource_id)
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the snapshot still exists",
                cli=f"az snapshot show --ids {rid} --query provisioningState -o tsv",
                expect="Succeeded",
            ),
            Step("action", "Delete the snapshot", cli=f"az snapshot delete --ids {rid}"),
            Step(
                "verify",
                "Wait until the snapshot is deleted",
                cli=f"az snapshot wait --ids {rid} --deleted",
            ),
        ],
        notes=["Deleting a snapshot cannot be undone."],
    )


TEMPLATES = {
    "AZ-DISK-UNATTACHED": Template(
        disk_unattached,
        "medium",
        False,
        (("azure_disk_id", "resource_id"),),
        backup_kind="snapshot",
    ),
    "AZ-PIP-UNASSOCIATED": Template(
        public_ip_unassociated, "low", False, (("azure_public_ip_id", "resource_id"),)
    ),
    "AZ-VM-STOPPED-NOT-DEALLOCATED": Template(
        vm_stopped, "low", True, (("azure_vm_id", "resource_id"),)
    ),
    "AZ-SNAPSHOT-OLD": Template(
        snapshot_old, "medium", False, (("azure_snapshot_id", "resource_id"),)
    ),
}
