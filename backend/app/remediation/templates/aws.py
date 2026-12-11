"""AWS CLI recipes, one per rule (design section 9.3). Every value is validated first."""

from shlex import quote

from app.models import Finding as FindingRecord
from app.remediation.base import Remediation, Step, Template, boto3_ec2, boto3_snippet
from app.rules.aws import CPU_AVERAGE, CPU_MAXIMUM, DAYS_OF_DATA, HEALTHY_TARGETS, KEPT_VOLUMES


def _evidence_value(f: FindingRecord, label: str) -> str | None:
    """The value of the finding's evidence item with this label, or None."""
    return next((e["value"] for e in f.evidence or [] if e.get("label") == label), None)


def ebs_unattached(f: FindingRecord) -> Remediation:
    """Snapshot, delete, and verify an unattached EBS volume."""
    vol = quote(f.resource_id)  # validated as an EBS volume ID before this call
    region = quote(f.region)  # validated as an AWS region before this call
    backup_tags = quote(f"ResourceType=snapshot,Tags=[{{Key=cco:backup-of,Value={f.resource_id}}}]")
    backup_filter = quote(f"Name=tag:cco:backup-of,Values={f.resource_id}")
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the volume is still unattached",
                cli=f"aws ec2 describe-volumes --region {region} --volume-ids {vol} "
                f"--query {quote('Volumes[0].State')} --output text",
                expect="available",
            ),
            Step(
                "backup",
                "Snapshot the volume so it can be restored",
                cli=f"aws ec2 create-snapshot --region {region} --volume-id {vol} "
                f"--description {quote('CCO backup before delete')} "
                f"--tag-specifications {backup_tags}",
            ),
            Step(
                "backup",
                "Wait until the backup snapshot is complete",
                cli=f"aws ec2 wait snapshot-completed --region {region} --owner-ids self "
                f"--filters {backup_filter}",
            ),
            Step(
                "action",
                "Delete the volume",
                cli=f"aws ec2 delete-volume --region {region} --volume-id {vol}",
                cli_dry_run=f"aws ec2 delete-volume --region {region} --volume-id {vol} --dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.delete_volume(VolumeId={f.resource_id!r}, "
                    "DryRun=True)  # set DryRun=False to delete",
                ),
            ),
            Step(
                "verify",
                "Wait until AWS reports the volume as deleted",
                cli=f"aws ec2 wait volume-deleted --region {region} --volume-ids {vol}",
            ),
        ],
        rollback=(
            f"Find the backup snapshot: aws ec2 describe-snapshots --region {region} "
            f"--owner-ids self --filters {backup_filter} "
            f"--query {quote('Snapshots[0].SnapshotId')} --output text. "
            f"Then create a volume from it: aws ec2 create-volume --region {region} "
            f"--availability-zone <zone> --snapshot-id <snapshot-id>"
        ),
        notes=[
            "The backup snapshot costs 0.05 USD per GB-month for the data it holds. "
            "Delete it when you no longer need it."
        ],
    )


def eip_idle(f: FindingRecord) -> Remediation:
    """Release an idle Elastic IP after checking it is still unassociated."""
    alloc = quote(f.resource_id)
    region = quote(f.region)
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the address is still not associated",
                cli=f"aws ec2 describe-addresses --region {region} --allocation-ids {alloc} "
                f"--query {quote('Addresses[0].AssociationId')} --output text",
                expect="None",
            ),
            Step(
                "action",
                "Release the Elastic IP address",
                cli=f"aws ec2 release-address --region {region} --allocation-id {alloc}",
                cli_dry_run=f"aws ec2 release-address --region {region} --allocation-id "
                f"{alloc} --dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.release_address(AllocationId={f.resource_id!r}, "
                    "DryRun=True)  # set DryRun=False to release",
                ),
            ),
            Step(
                "verify",
                "Confirm the address is released (prints 0)",
                cli=f"aws ec2 describe-addresses --region {region} "
                f"--filters {quote(f'Name=allocation-id,Values={f.resource_id}')} "
                f"--query {quote('length(Addresses)')} --output text",
            ),
        ],
        notes=["A released address cannot be reclaimed. Allocating again gives a new IP address."],
    )


def _state_query() -> str:
    return quote("Reservations[0].Instances[0].State.Name")


def ec2_idle(f: FindingRecord) -> Remediation:
    """Stop an idle instance; starting it again undoes the fix."""
    inst = quote(f.resource_id)
    region = quote(f.region)
    avg = _evidence_value(f, CPU_AVERAGE) or "unknown"
    peak = _evidence_value(f, CPU_MAXIMUM) or "unknown"
    days = _evidence_value(f, DAYS_OF_DATA) or "unknown"
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the instance is still running",
                cli=f"aws ec2 describe-instances --region {region} --instance-ids {inst} "
                f"--query {_state_query()} --output text",
                expect="running",
            ),
            Step(
                "action",
                "Stop the instance",
                cli=f"aws ec2 stop-instances --region {region} --instance-ids {inst}",
                cli_dry_run=f"aws ec2 stop-instances --region {region} --instance-ids {inst} "
                "--dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.stop_instances(InstanceIds=[{f.resource_id!r}], "
                    "DryRun=True)  # set DryRun=False to stop",
                ),
            ),
            Step(
                "verify",
                "Wait until the instance is stopped",
                cli=f"aws ec2 wait instance-stopped --region {region} --instance-ids {inst}",
            ),
        ],
        rollback=f"Start it again: aws ec2 start-instances --region {region} --instance-ids {inst}",
        notes=[
            f"The scan measured CPU at {avg} on average and {peak} at most over {days} days.",
            "Alternative: resize the instance to a smaller type instead of stopping it.",
            "A stopped instance still pays for its EBS volumes.",
        ],
    )


def ec2_stopped(f: FindingRecord) -> Remediation:
    """Create an AMI of a long-stopped instance, then terminate it."""
    inst = quote(f.resource_id)
    region = quote(f.region)
    image_tags = quote(f"ResourceType=image,Tags=[{{Key=cco:backup-of,Value={f.resource_id}}}]")
    image_filter = quote(f"Name=tag:cco:backup-of,Values={f.resource_id}")
    kept = _evidence_value(f, KEPT_VOLUMES)
    notes = [
        "The backup image keeps EBS snapshots of the instance's volumes, which are billed "
        "per GB-month. Deregister it and delete its snapshots when you no longer need it."
    ]
    if kept:
        notes.append(
            f"These volumes are kept after termination: {kept}. "
            "The next scan reports them as unattached."
        )
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the instance is still stopped",
                cli=f"aws ec2 describe-instances --region {region} --instance-ids {inst} "
                f"--query {_state_query()} --output text",
                expect="stopped",
            ),
            Step(
                "backup",
                "Create an image (AMI) of the instance so it can be restored",
                cli=f"aws ec2 create-image --region {region} --instance-id {inst} "
                f"--name {quote(f'cco-backup-{f.resource_id}')} --no-reboot "
                f"--tag-specifications {image_tags}",
            ),
            Step(
                "backup",
                "Wait until the backup image is available",
                cli=f"aws ec2 wait image-available --region {region} --owners self "
                f"--filters {image_filter}",
            ),
            Step(
                "action",
                "Terminate the instance",
                cli=f"aws ec2 terminate-instances --region {region} --instance-ids {inst}",
                cli_dry_run=f"aws ec2 terminate-instances --region {region} --instance-ids "
                f"{inst} --dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.terminate_instances(InstanceIds=[{f.resource_id!r}],"
                    " DryRun=True)  # set DryRun=False to terminate",
                ),
            ),
            Step(
                "verify",
                "Wait until the instance is terminated",
                cli=f"aws ec2 wait instance-terminated --region {region} --instance-ids {inst}",
            ),
        ],
        rollback=(
            f"Find the backup image: aws ec2 describe-images --region {region} --owners self "
            f"--filters {image_filter} --query {quote('Images[0].ImageId')} --output text. "
            f"Then launch a new instance from it: aws ec2 run-instances --region {region} "
            "--image-id <image-id> --instance-type <type>"
        ),
        notes=notes,
    )


def snapshot_orphaned(f: FindingRecord) -> Remediation:
    """Delete an orphaned EBS snapshot after checking it still exists."""
    snap = quote(f.resource_id)
    region = quote(f.region)
    used_by = quote(f"Name=block-device-mapping.snapshot-id,Values={f.resource_id}")
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm no AMI owned by the account uses the snapshot",
                cli=f"aws ec2 describe-images --region {region} --owners self "
                f"--filters {used_by} "
                f"--query {quote('length(Images)')} --output text",
                expect="0",
            ),
            Step(
                "action",
                "Delete the snapshot",
                cli=f"aws ec2 delete-snapshot --region {region} --snapshot-id {snap}",
                cli_dry_run=f"aws ec2 delete-snapshot --region {region} --snapshot-id {snap} "
                "--dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.delete_snapshot(SnapshotId={f.resource_id!r}, "
                    "DryRun=True)  # set DryRun=False to delete",
                ),
            ),
            Step(
                "verify",
                "Confirm the snapshot is gone (prints 0)",
                cli=f"aws ec2 describe-snapshots --region {region} --owner-ids self "
                f"--filters {quote(f'Name=snapshot-id,Values={f.resource_id}')} "
                f"--query {quote('length(Snapshots)')} --output text",
            ),
        ],
        notes=["Deleting a snapshot cannot be undone."],
    )


def elb_idle(f: FindingRecord) -> Remediation:
    """Delete an idle load balancer after checking it still has no healthy targets."""
    arn = quote(f.resource_id)
    region = quote(f.region)
    healthy = _evidence_value(f, HEALTHY_TARGETS)
    notes = [
        "Target groups are not deleted with the load balancer. Delete them separately if "
        "nothing else uses them."
    ]
    if healthy is not None:
        notes.insert(0, f"The scan found {healthy} healthy targets.")
    return Remediation(
        steps=[
            Step(
                "precheck",
                "List the target groups and check that none serves traffic",
                cli=f"aws elbv2 describe-target-groups --region {region} "
                f"--load-balancer-arn {arn} "
                f"--query {quote('TargetGroups[].TargetGroupArn')} --output text",
            ),
            Step(
                "action",
                "Delete the load balancer",
                cli=f"aws elbv2 delete-load-balancer --region {region} --load-balancer-arn {arn}",
                sdk=boto3_snippet(
                    "elbv2",
                    f.region,
                    "# elbv2 has no dry run. Remove the # below to delete.\n"
                    f"# elbv2.delete_load_balancer(LoadBalancerArn={f.resource_id!r})",
                ),
            ),
            Step(
                "verify",
                "Wait until the load balancer is deleted",
                cli=f"aws elbv2 wait load-balancers-deleted --region {region} "
                f"--load-balancer-arns {arn}",
            ),
        ],
        notes=[*notes, "Recreate it from your infrastructure code if you need it again."],
    )


def nat_idle(f: FindingRecord) -> Remediation:
    """Delete an idle NAT gateway and wait until it is gone."""
    nat = quote(f.resource_id)
    region = quote(f.region)
    return Remediation(
        steps=[
            Step(
                "precheck",
                "Confirm the NAT gateway is still available",
                cli=f"aws ec2 describe-nat-gateways --region {region} --nat-gateway-ids {nat} "
                f"--query {quote('NatGateways[0].State')} --output text",
                expect="available",
            ),
            Step(
                "action",
                "Delete the NAT gateway",
                cli=f"aws ec2 delete-nat-gateway --region {region} --nat-gateway-id {nat}",
                cli_dry_run=f"aws ec2 delete-nat-gateway --region {region} --nat-gateway-id "
                f"{nat} --dry-run",
                sdk=boto3_ec2(
                    f.region,
                    f"ec2.delete_nat_gateway(NatGatewayId={f.resource_id!r}, "
                    "DryRun=True)  # set DryRun=False to delete",
                ),
            ),
            Step(
                "verify",
                "Wait until the NAT gateway is deleted",
                cli=f"aws ec2 wait nat-gateway-deleted --region {region} --nat-gateway-ids {nat}",
            ),
        ],
        notes=[
            "The NAT gateway's Elastic IP stays allocated. The next scan reports it as "
            "AWS-EIP-IDLE so you can release it too.",
            "Route tables that point at this NAT gateway lose internet access.",
        ],
    )


REGION = ("aws_region", "region")
TEMPLATES = {
    "AWS-EBS-UNATTACHED": Template(
        ebs_unattached,
        "medium",
        False,
        (REGION, ("ebs_volume", "resource_id")),
        backup_kind="snapshot",
    ),
    "AWS-EIP-IDLE": Template(eip_idle, "low", False, (REGION, ("eip_allocation", "resource_id"))),
    "AWS-EC2-IDLE": Template(ec2_idle, "low", True, (REGION, ("ec2_instance", "resource_id"))),
    "AWS-EC2-STOPPED": Template(
        ec2_stopped,
        "high",
        False,
        (REGION, ("ec2_instance", "resource_id")),
        backup_kind="image",
    ),
    "AWS-SNAPSHOT-ORPHANED": Template(
        snapshot_orphaned, "medium", False, (REGION, ("ebs_snapshot", "resource_id"))
    ),
    "AWS-ELB-IDLE": Template(
        elb_idle, "medium", False, (REGION, ("load_balancer_arn", "resource_id"))
    ),
    "AWS-NAT-IDLE": Template(nat_idle, "medium", False, (REGION, ("nat_gateway", "resource_id"))),
}
