"""AWS rules (rules catalog in requirements section 7, decision map in design 8.1)."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import timedelta
from decimal import Decimal

from app.rules.base import (
    Category,
    Confidence,
    Evidence,
    FindingDraft,
    Needs,
    billing_draft,
    draft_from,
)
from app.rules.context import CostEntry, RuleContext
from app.rules.helpers import parse_datetime, parse_number, pct, quantity

# Evidence labels the remediation templates read back, defined once for both sides.
CPU_AVERAGE = "CPU average"
CPU_MAXIMUM = "CPU maximum"
DAYS_OF_DATA = "Days of data"
KEPT_VOLUMES = "Volumes kept after termination"
HEALTHY_TARGETS = "Healthy targets"

# The ELB rule covers Application and Network Load Balancers only (rules catalog).
LOAD_BALANCER_TYPES = ("application", "network")
LOAD_BALANCER_ARN_MARKERS = (":loadbalancer/app/", ":loadbalancer/net/")


def _billing_groups(ctx: RuleContext, marker: str) -> dict[tuple[str, str], list[CostEntry]]:
    """Cost entries whose usage type contains `marker`, by (account, resource key)."""
    groups: dict[tuple[str, str], list[CostEntry]] = defaultdict(list)
    for entry in ctx.costs.entries:
        if marker in entry.usage_type:
            groups[(entry.account_id, entry.resource_key)].append(entry)
    return groups


def total_quantity(entries: Iterable[CostEntry]) -> Decimal:
    """The summed billed quantity of the entries (hours, GB, or capacity units)."""
    return sum((e.quantity for e in entries), Decimal(0))


class EbsUnattachedRule:
    id = "AWS-EBS-UNATTACHED"
    provider = "aws"
    resource_type = "ebs_volume"
    title = "Unattached EBS volume"
    description = "An EBS volume that no instance uses. AWS bills it every hour."
    needs: Needs = "inventory"
    category: Category = "unattached_storage"
    confidence: Confidence = "high"
    recommended_action = "Snapshot, then delete the volume"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("ebs_volume"):
            if r.state != "available":
                continue
            volume_type = r.attributes.get("volume_type", "gp3")
            yield draft_from(
                self,
                r,
                title=f"Unattached {volume_type} volume, {r.size_gb} GB",
                evidence=[
                    Evidence("State", r.state),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("Volume type", volume_type),
                ],
                estimate_inputs={"volume_type": volume_type, "size_gb": r.size_gb},
            )


class EipIdleRule:
    id = "AWS-EIP-IDLE"
    provider = "aws"
    resource_type = "elastic_ip"
    title = "Idle Elastic IP address"
    description = (
        "An Elastic IP that is not associated with a running resource, or that billing shows "
        "as an idle address. AWS bills every public IPv4 address by the hour."
    )
    needs: Needs = "either"
    category: Category = "unused_network"
    confidence: Confidence = "high"
    recommended_action = "Release the address"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("elastic_ip"):
            if r.state == "associated" or r.attributes.get("association_id"):
                continue
            public_ip = r.attributes.get("public_ip")
            yield draft_from(
                self,
                r,
                title=f"Idle Elastic IP {public_ip or r.resource_id}",
                evidence=[
                    Evidence("State", r.state or "unassociated"),
                    Evidence("Public IP", str(public_ip or "unknown")),
                    Evidence(
                        "Allocation ID", str(r.attributes.get("allocation_id") or r.resource_id)
                    ),
                ],
                estimate_inputs={"public_ip": public_ip},
            )
        # Billing branch: idle addresses the inventory does not know (R3.3).
        for (account_id, key), entries in _billing_groups(ctx, "IdleAddress").items():
            if key in ctx.known_keys:
                continue
            raw = key.removeprefix("ip:")
            yield billing_draft(
                self,
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=raw,
                title=f"Idle Elastic IP {raw} (billing only)",
                evidence=[
                    Evidence("Usage type", entries[0].usage_type),
                    Evidence("Idle hours billed", quantity(total_quantity(entries))),
                    Evidence("Source", "Billing export only. No inventory record."),
                ],
                estimate_inputs={"public_ip": raw if key.startswith("ip:") else None},
            )


class Ec2IdleRule:
    id = "AWS-EC2-IDLE"
    provider = "aws"
    resource_type = "ec2_instance"
    title = "Idle EC2 instance"
    description = (
        "A running instance whose CPU stayed low over the lookback period. "
        "It is billed for every hour it runs."
    )
    needs: Needs = "inventory"
    category: Category = "idle_compute"
    confidence: Confidence = "medium"
    recommended_action = "Stop the instance, or resize it"
    thresholds = (
        "ec2_idle_cpu_avg_pct",
        "ec2_idle_cpu_max_pct",
        "ec2_idle_lookback_days",
        "ec2_idle_min_days",
    )

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        t = ctx.thresholds
        for r in ctx.resources("ec2_instance"):
            if r.state != "running":
                continue
            avg = parse_number(r.metrics.get("cpu_avg_pct"))
            peak = parse_number(r.metrics.get("cpu_max_pct"))
            days = parse_number(r.metrics.get("metric_days")) or 0
            if avg is None or peak is None or days <= 0 or days < t.ec2_idle_min_days:
                continue  # no data, no finding
            if not (avg < t.ec2_idle_cpu_avg_pct and peak < t.ec2_idle_cpu_max_pct):
                continue
            instance_type = r.attributes.get("instance_type", "unknown")
            yield draft_from(
                self,
                r,
                title=f"Idle {instance_type} instance",
                evidence=[
                    Evidence(CPU_AVERAGE, pct(avg)),
                    Evidence(CPU_MAXIMUM, pct(peak)),
                    Evidence(DAYS_OF_DATA, str(int(days))),
                    Evidence("Instance type", instance_type),
                ],
                estimate_inputs={"instance_type": instance_type},
            )


class Ec2StoppedRule:
    id = "AWS-EC2-STOPPED"
    provider = "aws"
    resource_type = "ec2_instance"
    title = "Long-stopped EC2 instance"
    description = (
        "An instance stopped for a long time. It has no compute charge, but its attached "
        "volumes are still billed."
    )
    needs: Needs = "inventory"
    category: Category = "idle_compute"
    confidence: Confidence = "high"
    recommended_action = "Create an AMI, then terminate"
    thresholds = ("ec2_stopped_days",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        volumes = {v.resource_key: v for v in ctx.resources("ebs_volume")}
        for r in ctx.resources("ec2_instance"):
            if r.state != "stopped":
                continue
            since = parse_datetime(r.attributes.get("stopped_since"))
            if since is None:
                continue
            stopped = ctx.now - since
            if stopped <= timedelta(days=ctx.thresholds.ec2_stopped_days):
                continue
            kept = set(r.attributes.get("kept_volume_ids") or [])
            billed = [v for v in r.attributes.get("attached_volume_ids") or [] if v not in kept]
            if not billed:
                continue  # termination would save nothing
            evidence = [
                Evidence("State", "stopped"),
                Evidence("Stopped since", since.date().isoformat()),
                Evidence("Days stopped", str(stopped.days)),
                Evidence("Volumes deleted on termination", ", ".join(billed)),
            ]
            if kept:
                evidence.append(Evidence(KEPT_VOLUMES, ", ".join(sorted(kept))))
            yield draft_from(
                self,
                r,
                title=f"Instance stopped for {stopped.days} days",
                evidence=evidence,
                estimate_inputs={
                    "volume_ids": billed,
                    # An empty entry has no price, so a volume missing from the inventory
                    # makes the whole estimate unknown instead of silently cheaper.
                    "volumes": [
                        {
                            "volume_type": volumes[v].attributes.get("volume_type", "gp3"),
                            "size_gb": volumes[v].size_gb,
                        }
                        if v in volumes
                        else {}
                        for v in billed
                    ],
                },
            )


class SnapshotOrphanedRule:
    id = "AWS-SNAPSHOT-ORPHANED"
    provider = "aws"
    resource_type = "ebs_snapshot"
    title = "Orphaned EBS snapshot"
    description = (
        "An old snapshot whose source volume no longer exists and that no AMI owned by "
        "the account uses."
    )
    needs: Needs = "inventory"
    category: Category = "stale_backup"
    confidence: Confidence = "medium"
    recommended_action = "Delete the snapshot"
    thresholds = ("snapshot_age_days",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        live_volumes = {v.resource_key for v in ctx.resources("ebs_volume")}
        ami_snapshots = {
            s for ami in ctx.resources("ami") for s in ami.attributes.get("snapshot_ids") or []
        }
        for r in ctx.resources("ebs_snapshot"):
            if r.created_at is None:
                continue
            # Compare times, not whole days, so a threshold of 0 flags a minutes-old snapshot.
            age = ctx.now - r.created_at
            if age <= timedelta(days=ctx.thresholds.snapshot_age_days):
                continue
            source = r.attributes.get("source_volume_id")
            if source and source in live_volumes:
                continue
            if r.attributes.get("used_by_ami_ids") or r.resource_id in ami_snapshots:
                continue
            yield draft_from(
                self,
                r,
                title=f"Orphaned snapshot, {r.size_gb} GB, {age.days} days old",
                evidence=[
                    Evidence("Age", f"{age.days} days"),
                    Evidence("Source volume", f"{source or 'unknown'} (no longer exists)"),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("Used by an AMI", "No"),
                ],
                estimate_inputs={"size_gb": r.size_gb},
            )


class ElbIdleRule:
    id = "AWS-ELB-IDLE"
    provider = "aws"
    resource_type = "load_balancer"
    title = "Idle load balancer"
    description = (
        "An Application or Network Load Balancer with no healthy targets, or with billed "
        "hours but almost no capacity units used."
    )
    needs: Needs = "either"
    category: Category = "idle_load_balancer"
    confidence: Confidence = "medium"
    recommended_action = "Delete the load balancer"
    thresholds = ("elb_idle_lcu_max",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("load_balancer"):
            if r.attributes.get("type", "application") not in LOAD_BALANCER_TYPES:
                continue
            healthy = parse_number(r.attributes.get("healthy_target_count"))
            if healthy is None or healthy > 0:
                continue
            yield draft_from(
                self,
                r,
                title=f"Load balancer {r.name or r.resource_id} has no healthy targets",
                evidence=[
                    Evidence("Type", str(r.attributes.get("type", "unknown"))),
                    Evidence(HEALTHY_TARGETS, "0"),
                    Evidence("State", r.state or "unknown"),
                ],
            )
        # Billing branch: ALB and NLB ARNs with billed hours and almost no capacity units.
        lcu = _billing_groups(ctx, "LCUUsage")
        for (account_id, key), entries in _billing_groups(ctx, "LoadBalancerUsage").items():
            if key in ctx.known_keys or not any(m in key for m in LOAD_BALANCER_ARN_MARKERS):
                continue
            used = total_quantity(lcu.get((account_id, key), []))
            if used >= Decimal(str(ctx.thresholds.elb_idle_lcu_max)):
                continue
            name = key.split("/")[-2]  # arn:...:loadbalancer/app/<name>/<id>
            yield billing_draft(
                self,
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=key,
                resource_name=name,
                title=f"Load balancer {name} used {quantity(used)} LCU (billing only)",
                evidence=[
                    Evidence("Capacity units used", f"{quantity(used)} LCU"),
                    Evidence("Source", "Billing export only. No inventory record."),
                ],
            )


class NatIdleRule:
    id = "AWS-NAT-IDLE"
    provider = "aws"
    resource_type = "nat_gateway"
    title = "Idle NAT gateway"
    description = "A NAT gateway billed by the hour that processed almost no data."
    needs: Needs = "billing"
    category: Category = "unused_network"
    confidence: Confidence = "medium"
    recommended_action = "Delete the NAT gateway and release its IP"
    thresholds = ("nat_idle_gb_max",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        # Billing only, with no inventory branch, so it does not skip known keys.
        data = _billing_groups(ctx, "NatGateway-Bytes")
        for (account_id, key), entries in _billing_groups(ctx, "NatGateway-Hours").items():
            gb = total_quantity(data.get((account_id, key), []))
            if gb >= Decimal(str(ctx.thresholds.nat_idle_gb_max)):
                continue
            covered = max(e.last_end for e in entries) - min(e.first_start for e in entries)
            days = min(max(covered.days, 1), ctx.costs.window_days)
            yield billing_draft(
                self,
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=key,
                title=f"NAT gateway processed {gb:.2f} GB in {days} days",
                evidence=[
                    Evidence("Data processed", f"{gb:.2f} GB"),
                    Evidence("Hours billed", quantity(total_quantity(entries))),
                ],
            )
