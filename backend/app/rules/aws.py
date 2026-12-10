"""AWS rules (rules catalog in requirements section 7, decision map in design 8.1)."""

from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal

from app.ingest.keys import elastic_ip_key
from app.rules.base import Evidence, FindingDraft
from app.rules.context import CostEntry, RuleContext
from app.rules.helpers import date, days_between, number, pct


def _billing_groups(ctx: RuleContext, marker: str) -> dict[tuple[str, str], list[CostEntry]]:
    groups: dict[tuple[str, str], list[CostEntry]] = defaultdict(list)
    for entry in ctx.costs.entries:
        if marker in entry.usage_type:
            groups[(entry.account_id, entry.resource_key)].append(entry)
    return groups


class EbsUnattachedRule:
    id = "AWS-EBS-UNATTACHED"
    provider = "aws"
    resource_type = "ebs_volume"
    title = "Unattached EBS volume"
    description = "An EBS volume that no instance uses. AWS bills it every hour."
    needs = "inventory"
    category = "unattached_storage"
    confidence = "high"
    recommended_action = "Snapshot, then delete the volume"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("ebs_volume"):
            if r.state != "available":
                continue
            volume_type = r.attributes.get("volume_type", "gp3")
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Unattached {volume_type} volume, {r.size_gb} GB",
                category="unattached_storage",
                confidence="high",
                evidence=[
                    Evidence("State", r.state),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("Volume type", volume_type),
                ],
                recommended_action=self.recommended_action,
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
    needs = "either"
    category = "unused_network"
    confidence = "high"
    recommended_action = "Release the address"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("elastic_ip"):
            if r.state == "associated" or r.attributes.get("association_id"):
                continue
            public_ip = r.attributes.get("public_ip")
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Idle Elastic IP {public_ip or r.resource_id}",
                category="unused_network",
                confidence="high",
                evidence=[
                    Evidence("State", r.state or "unassociated"),
                    Evidence("Public IP", str(public_ip or "unknown")),
                    Evidence(
                        "Allocation ID", str(r.attributes.get("allocation_id") or r.resource_id)
                    ),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={"public_ip": public_ip},
            )
        # Billing branch: idle addresses the inventory does not know (R3.3).
        for (account_id, key), entries in _billing_groups(ctx, "IdleAddress").items():
            if key in ctx.known_keys:
                continue
            raw = key.removeprefix("ip:")
            hours = sum((e.quantity for e in entries), Decimal(0))
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=raw,
                resource_type="elastic_ip",
                resource_name=None,
                title=f"Idle Elastic IP {raw} (billing only)",
                category="unused_network",
                confidence="high",
                evidence=[
                    Evidence("Usage type", entries[0].usage_type),
                    Evidence("Idle hours billed", f"{hours.normalize():f}"),
                    Evidence("Source", "Billing export only. No inventory record."),
                ],
                recommended_action=self.recommended_action,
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
    needs = "inventory"
    category = "idle_compute"
    confidence = "medium"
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
            avg = number(r.metrics.get("cpu_avg_pct"))
            peak = number(r.metrics.get("cpu_max_pct"))
            days = number(r.metrics.get("metric_days")) or 0
            if avg is None or peak is None or days < max(t.ec2_idle_min_days, 0) or days == 0:
                continue  # no data, no finding
            if not (avg < t.ec2_idle_cpu_avg_pct and peak < t.ec2_idle_cpu_max_pct):
                continue
            instance_type = r.attributes.get("instance_type", "unknown")
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Idle {instance_type} instance",
                category="idle_compute",
                confidence="medium",
                evidence=[
                    Evidence("CPU average", pct(avg)),
                    Evidence("CPU maximum", pct(peak)),
                    Evidence("Days of data", str(int(days))),
                    Evidence("Instance type", instance_type),
                ],
                recommended_action=self.recommended_action,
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
    needs = "inventory"
    category = "idle_compute"
    confidence = "high"
    recommended_action = "Create an AMI, then terminate"
    thresholds = ("ec2_stopped_days",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        volumes = {v.resource_key: v for v in ctx.resources("ebs_volume")}
        for r in ctx.resources("ec2_instance"):
            if r.state != "stopped":
                continue
            since = date(r.attributes.get("stopped_since"))
            if since is None:
                continue
            stopped_days = days_between(since, ctx.now)
            if stopped_days <= ctx.thresholds.ec2_stopped_days:
                continue
            kept = set(r.attributes.get("kept_volume_ids") or [])
            billed = [v for v in r.attributes.get("attached_volume_ids") or [] if v not in kept]
            if not billed:
                continue  # termination would save nothing
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Instance stopped for {stopped_days} days",
                category="idle_compute",
                confidence="high",
                evidence=[
                    Evidence("State", "stopped"),
                    Evidence("Stopped since", since.date().isoformat()),
                    Evidence("Days stopped", str(stopped_days)),
                    Evidence("Volumes deleted on termination", ", ".join(billed)),
                    *(
                        [Evidence("Volumes kept after termination", ", ".join(sorted(kept)))]
                        if kept
                        else []
                    ),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={
                    "volume_ids": billed,
                    "volumes": [
                        {
                            "volume_type": volumes[v].attributes.get("volume_type", "gp3"),
                            "size_gb": volumes[v].size_gb,
                        }
                        for v in billed
                        if v in volumes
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
    needs = "inventory"
    category = "stale_backup"
    confidence = "medium"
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
            age = days_between(r.created_at, ctx.now)
            if age <= ctx.thresholds.snapshot_age_days:
                continue
            source = r.attributes.get("source_volume_id")
            if source and source in live_volumes:
                continue
            if r.attributes.get("used_by_ami_ids") or r.resource_id in ami_snapshots:
                continue
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Orphaned snapshot, {r.size_gb} GB, {age} days old",
                category="stale_backup",
                confidence="medium",
                evidence=[
                    Evidence("Age", f"{age} days"),
                    Evidence("Source volume", f"{source or 'unknown'} (no longer exists)"),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("Used by an AMI", "No"),
                ],
                recommended_action=self.recommended_action,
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
    needs = "either"
    category = "idle_load_balancer"
    confidence = "medium"
    recommended_action = "Delete the load balancer"
    thresholds = ("elb_idle_lcu_max",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("load_balancer"):
            healthy = number(r.attributes.get("healthy_target_count"))
            if healthy is None or healthy > 0:
                continue
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=r.account_id,
                region=r.region,
                resource_key=r.resource_key,
                resource_id=r.resource_id,
                resource_type=r.resource_type,
                resource_name=r.name,
                title=f"Load balancer {r.name or r.resource_id} has no healthy targets",
                category="idle_load_balancer",
                confidence="medium",
                evidence=[
                    Evidence("Type", str(r.attributes.get("type", "unknown"))),
                    Evidence("Healthy targets", "0"),
                    Evidence("State", r.state or "unknown"),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={},
            )
        lcu = _billing_groups(ctx, "LCUUsage")
        for (account_id, key), entries in _billing_groups(ctx, "LoadBalancerUsage").items():
            if key in ctx.known_keys:
                continue
            used = sum((e.quantity for e in lcu.get((account_id, key), [])), Decimal(0))
            if used >= Decimal(str(ctx.thresholds.elb_idle_lcu_max)):
                continue
            name = key.rsplit("/", 2)[-2] if key.count("/") >= 2 else key
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=key,
                resource_type="load_balancer",
                resource_name=name,
                title=f"Load balancer {name} used {used.normalize():f} LCU (billing only)",
                category="idle_load_balancer",
                confidence="medium",
                evidence=[
                    Evidence("Capacity units used", f"{used.normalize():f} LCU"),
                    Evidence("Source", "Billing export only. No inventory record."),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={},
            )


class NatIdleRule:
    id = "AWS-NAT-IDLE"
    provider = "aws"
    resource_type = "nat_gateway"
    title = "Idle NAT gateway"
    description = "A NAT gateway billed by the hour that processed almost no data."
    needs = "billing"
    category = "unused_network"
    confidence = "medium"
    recommended_action = "Delete the NAT gateway and release its IP"
    thresholds = ("nat_idle_gb_max",)

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        # Billing only, with no inventory branch, so it does not skip known keys.
        data = _billing_groups(ctx, "NatGateway-Bytes")
        for (account_id, key), entries in _billing_groups(ctx, "NatGateway-Hours").items():
            gb = sum((e.quantity for e in data.get((account_id, key), [])), Decimal(0))
            if gb >= Decimal(str(ctx.thresholds.nat_idle_gb_max)):
                continue
            yield FindingDraft(
                rule_id=self.id,
                provider="aws",
                account_id=account_id,
                region=entries[0].region,
                resource_key=key,
                resource_id=key,
                resource_type="nat_gateway",
                resource_name=None,
                title=f"NAT gateway processed {gb:.2f} GB in {ctx.costs.window_days} days",
                category="unused_network",
                confidence="medium",
                evidence=[
                    Evidence("Data processed", f"{gb:.2f} GB"),
                    Evidence("Hours billed", f"{sum((e.quantity for e in entries), Decimal(0)):f}"),
                ],
                recommended_action=self.recommended_action,
                estimate_inputs={},
            )


def eip_alternate_keys(resources) -> set[str]:
    keys = set()
    for r in resources:
        if r.resource_type == "elastic_ip":
            alt = elastic_ip_key(r.attributes.get("public_ip"))
            if alt:
                keys.add(alt)
    return keys
