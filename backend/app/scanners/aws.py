"""Read-only AWS scanner (R2.3, design sections 6.3 and 12.3).

`collect(regions)` asks STS for the account, then reads each region with paginated
Describe calls and CloudWatch `GetMetricData` queries (up to 500 per request). It returns
records in the inventory shape (design section 6.3), so a scan and an inventory upload feed
the rules the same way.

Every call it makes is in `infra/terraform/policies/scanner-readonly.json`. It never writes.
"""

import re
import statistics
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
from botocore import xform_name
from botocore.config import Config
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    EndpointConnectionError,
    NoCredentialsError,
    TokenRetrievalError,
)

from app.ingest.keys import resource_key
from app.ingest.records import ResourceRecord

# IAM action prefix for each boto3 client, used in error messages.
IAM_PREFIX = {
    "ec2": "ec2",
    "elbv2": "elasticloadbalancing",
    "cloudwatch": "cloudwatch",
    "sts": "sts",
}
ACCESS_DENIED = {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}
BAD_CREDENTIALS = {
    "ExpiredToken",
    "ExpiredTokenException",
    "RequestExpired",
    "InvalidClientTokenId",
    "AuthFailure",
    "UnrecognizedClientException",
    "SignatureDoesNotMatch",
}
# Standard retries back off on throttling. Short timeouts stop one slow endpoint from
# holding the scan lock for minutes.
CLIENT_CONFIG = Config(
    retries={"mode": "standard", "max_attempts": 5}, connect_timeout=5, read_timeout=30
)
# Load balancer types the ELB rule covers (R2.3). Gateway load balancers are skipped.
LOAD_BALANCER_TYPES = ("application", "network")
# "User initiated (2026-10-01 12:00:00 GMT)" in StateTransitionReason. Some tools write UTC.
STOPPED_AT = re.compile(r"\((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (?:GMT|UTC)\)")
METRIC_BATCH = 500  # the GetMetricData limit per request


class ScanError(Exception):
    """A scan failure with a message that says what to fix (R2.4)."""


@dataclass
class ScanResult:
    """The account the credentials belong to and every resource found in the regions."""

    account_id: str
    records: list[ResourceRecord]


def collect(
    regions: list[str],
    *,
    now: datetime,
    lookback_days: int = 14,
    session: boto3.Session | None = None,
) -> ScanResult:
    """Read every supported resource in `regions`. Raises ScanError on any AWS failure."""
    session = session or boto3.Session()
    # The regional STS endpoint, so the scan stays inside the regions it was given.
    sts = session.client("sts", region_name=regions[0], config=CLIENT_CONFIG)
    with aws_errors("sts", "GetCallerIdentity", regions[0]):
        account_id = sts.get_caller_identity()["Account"]
    records: list[ResourceRecord] = []
    for region in regions:
        records += RegionScan(session, account_id, region, now, lookback_days).collect()
    return ScanResult(account_id, records)


@contextmanager
def aws_errors(service: str, operation: str, region: str) -> Iterator[None]:
    """Turn boto3 exceptions into a ScanError that names the credential or permission."""
    try:
        yield
    except (NoCredentialsError, TokenRetrievalError) as error:
        raise ScanError(
            "No usable AWS credentials. Sign in (for example `aws login --profile cco`) "
            "and start CCO with AWS_PROFILE set, or attach the CCO instance role, then "
            "scan again. In Docker, add docker-compose.aws.yml to mount your sign-in."
        ) from error
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "Unknown")
        action = f"{IAM_PREFIX.get(service, service)}:{error.operation_name or operation}"
        if code in ACCESS_DENIED:
            raise ScanError(
                f"AccessDenied: {action} in {region}. Add it to the CCO read-only policy."
            ) from error
        if code in BAD_CREDENTIALS:
            raise ScanError(
                "The AWS credentials are not valid or have expired. Sign in again."
            ) from error
        message = error.response.get("Error", {}).get("Message", "")
        raise ScanError(f"{code} from {action} in {region}: {message}".strip()) from error
    except EndpointConnectionError as error:
        raise ScanError(f"Cannot reach the AWS {service} endpoint in {region}.") from error
    except BotoCoreError as error:
        raise ScanError(f"AWS {service} call failed in {region}: {error}") from error


def _tags(item: dict[str, Any]) -> dict[str, str]:
    return {t["Key"]: t["Value"] for t in item.get("Tags") or []}


def _aware(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class RegionScan:
    """Collects one region. Each `_<type>` method returns records for one resource type."""

    def __init__(
        self,
        session: boto3.Session,
        account_id: str,
        region: str,
        now: datetime,
        lookback_days: int,
    ) -> None:
        self.account_id = account_id
        self.region = region
        self.now = now
        self.lookback_days = lookback_days
        self.ec2 = session.client("ec2", region_name=region, config=CLIENT_CONFIG)
        self.elbv2 = session.client("elbv2", region_name=region, config=CLIENT_CONFIG)
        self.cloudwatch = session.client("cloudwatch", region_name=region, config=CLIENT_CONFIG)

    def collect(self) -> list[ResourceRecord]:
        """Every supported resource in the region, with metrics for instances and NAT gateways."""
        images = self._images()
        used_by: dict[str, list[str]] = defaultdict(list)
        for image in images:
            for snapshot_id in image.attributes["snapshot_ids"]:
                used_by[snapshot_id].append(image.resource_id)
        instances, nat_gateways = self._with_metrics(self._instances(), self._nat_gateways())
        return [
            *self._volumes(),
            *self._addresses(),
            *instances,
            *self._snapshots(used_by),
            *images,
            *self._load_balancers(),
            *nat_gateways,
        ]

    def _pages(self, client: Any, service: str, operation: str, **params: Any) -> Iterator[dict]:
        """Every response page of one operation, with AWS errors turned into ScanError."""
        method = xform_name(operation)
        with aws_errors(service, operation, self.region):
            if client.can_paginate(method):
                yield from client.get_paginator(method).paginate(**params)
            else:
                yield getattr(client, method)(**params)

    def _record(self, resource_id: str, resource_type: str, **fields: Any) -> ResourceRecord:
        return ResourceRecord(
            provider="aws",
            account_id=self.account_id,
            resource_key=resource_key(resource_id) or resource_id,
            resource_id=resource_id,
            resource_type=resource_type,
            region=self.region,
            **fields,
        )

    def _volumes(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeVolumes"):
            for v in page["Volumes"]:
                tags = _tags(v)
                attachments = v.get("Attachments") or []
                attributes = {"volume_type": v.get("VolumeType")}
                if v.get("Iops") is not None:
                    attributes["iops"] = v["Iops"]
                records.append(
                    self._record(
                        v["VolumeId"],
                        "ebs_volume",
                        name=tags.get("Name"),
                        state=v.get("State"),
                        attached_to=attachments[0].get("InstanceId") if attachments else None,
                        size_gb=v.get("Size"),
                        created_at=_aware(v.get("CreateTime")),
                        attributes=attributes,
                        tags=tags,
                    )
                )
        return records

    def _addresses(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeAddresses"):
            for a in page["Addresses"]:
                if "AllocationId" not in a:
                    continue  # EC2-Classic addresses have no allocation ID and no longer exist
                tags = _tags(a)
                association = a.get("AssociationId")
                records.append(
                    self._record(
                        a["AllocationId"],
                        "elastic_ip",
                        name=tags.get("Name"),
                        state="associated" if association else "unassociated",
                        attached_to=a.get("InstanceId") or a.get("NetworkInterfaceId"),
                        attributes={
                            "allocation_id": a["AllocationId"],
                            "public_ip": a.get("PublicIp"),
                            "association_id": association,
                        },
                        tags=tags,
                    )
                )
        return records

    def _instances(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeInstances"):
            for reservation in page["Reservations"]:
                for i in reservation["Instances"]:
                    state = i.get("State", {}).get("Name")
                    if state in ("terminated", "shutting-down"):
                        continue
                    tags = _tags(i)
                    volumes = [m["Ebs"] for m in i.get("BlockDeviceMappings") or [] if "Ebs" in m]
                    attributes: dict[str, Any] = {
                        "instance_type": i.get("InstanceType"),
                        "attached_volume_ids": [v["VolumeId"] for v in volumes],
                        "kept_volume_ids": [
                            v["VolumeId"] for v in volumes if not v.get("DeleteOnTermination", True)
                        ],
                    }
                    stopped = STOPPED_AT.search(i.get("StateTransitionReason") or "")
                    if state == "stopped" and stopped:
                        attributes["stopped_since"] = stopped.group(1).replace(" ", "T") + "Z"
                    records.append(
                        self._record(
                            i["InstanceId"],
                            "ec2_instance",
                            name=tags.get("Name"),
                            state=state,
                            created_at=_aware(i.get("LaunchTime")),
                            attributes=attributes,
                            tags=tags,
                        )
                    )
        return records

    def _snapshots(self, used_by: dict[str, list[str]]) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeSnapshots", OwnerIds=["self"]):
            for s in page["Snapshots"]:
                tags = _tags(s)
                records.append(
                    self._record(
                        s["SnapshotId"],
                        "ebs_snapshot",
                        name=tags.get("Name"),
                        state=s.get("State"),
                        size_gb=s.get("VolumeSize"),
                        created_at=_aware(s.get("StartTime")),
                        attributes={
                            "source_volume_id": s.get("VolumeId"),
                            "used_by_ami_ids": sorted(used_by.get(s["SnapshotId"], [])),
                        },
                        tags=tags,
                    )
                )
        return records

    def _images(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeImages", Owners=["self"]):
            for image in page["Images"]:
                tags = _tags(image)
                mappings = image.get("BlockDeviceMappings") or []
                snapshot_ids = [
                    m["Ebs"]["SnapshotId"] for m in mappings if m.get("Ebs", {}).get("SnapshotId")
                ]
                records.append(
                    self._record(
                        image["ImageId"],
                        "ami",
                        name=tags.get("Name") or image.get("Name"),
                        state=image.get("State"),
                        created_at=_aware(image.get("CreationDate")),
                        attributes={"snapshot_ids": snapshot_ids},
                        tags=tags,
                    )
                )
        return records

    def _load_balancers(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.elbv2, "elbv2", "DescribeLoadBalancers"):
            for lb in page["LoadBalancers"]:
                if lb.get("Type") not in LOAD_BALANCER_TYPES:
                    continue
                arn = lb["LoadBalancerArn"]
                records.append(
                    self._record(
                        arn,
                        "load_balancer",
                        name=lb.get("LoadBalancerName"),
                        state=lb.get("State", {}).get("Code"),
                        created_at=_aware(lb.get("CreatedTime")),
                        attributes={
                            "type": lb.get("Type"),
                            "healthy_target_count": self._healthy_targets(arn),
                            "arn": arn,
                        },
                    )
                )
        return records

    def _healthy_targets(self, load_balancer_arn: str) -> int:
        healthy = 0
        pages = self._pages(
            self.elbv2, "elbv2", "DescribeTargetGroups", LoadBalancerArn=load_balancer_arn
        )
        for page in pages:
            for group in page["TargetGroups"]:
                health = self._pages(
                    self.elbv2,
                    "elbv2",
                    "DescribeTargetHealth",
                    TargetGroupArn=group["TargetGroupArn"],
                )
                for result in health:
                    healthy += sum(
                        1
                        for t in result["TargetHealthDescriptions"]
                        if t.get("TargetHealth", {}).get("State") == "healthy"
                    )
        return healthy

    def _nat_gateways(self) -> list[ResourceRecord]:
        records = []
        for page in self._pages(self.ec2, "ec2", "DescribeNatGateways"):
            for nat in page["NatGateways"]:
                if nat.get("State") in ("deleted", "deleting", "failed"):
                    continue
                tags = _tags(nat)
                records.append(
                    self._record(
                        nat["NatGatewayId"],
                        "nat_gateway",
                        name=tags.get("Name"),
                        state=nat.get("State"),
                        created_at=_aware(nat.get("CreateTime")),
                        attributes={
                            "allocation_ids": [
                                a["AllocationId"]
                                for a in nat.get("NatGatewayAddresses") or []
                                if a.get("AllocationId")
                            ]
                        },
                        tags=tags,
                    )
                )
        return records

    def _with_metrics(
        self, instances: list[ResourceRecord], nat_gateways: list[ResourceRecord]
    ) -> tuple[list[ResourceRecord], list[ResourceRecord]]:
        """Return the records with `metrics` from one GetMetricData batch (design section 8.3).

        Running instances get hourly CPU averages and daily network totals. NAT gateways get
        the bytes they processed over the window: every byte that enters the gateway, from
        the private side (BytesInFromSource) and from the internet (BytesInFromDestination).
        A resource with no data keeps empty metrics, and the rules give it no finding.
        """
        queries: list[dict[str, Any]] = []
        owners: dict[str, tuple[str, str]] = {}  # query ID -> (resource ID, metric kind)

        def add(
            kind: str, record: ResourceRecord, namespace: str, metric: str, period: int, stat: str
        ) -> None:
            query_id = f"{kind}{len(queries)}"
            owners[query_id] = (record.resource_id, kind)
            dimension = "InstanceId" if namespace == "AWS/EC2" else "NatGatewayId"
            queries.append(
                {
                    "Id": query_id,
                    "MetricStat": {
                        "Metric": {
                            "Namespace": namespace,
                            "MetricName": metric,
                            "Dimensions": [{"Name": dimension, "Value": record.resource_id}],
                        },
                        "Period": period,
                        "Stat": stat,
                    },
                    "ReturnData": True,
                }
            )

        for record in instances:
            if record.state == "running":
                add("cpu", record, "AWS/EC2", "CPUUtilization", 3600, "Average")
                add("netin", record, "AWS/EC2", "NetworkIn", 86400, "Sum")
                add("netout", record, "AWS/EC2", "NetworkOut", 86400, "Sum")
        for record in nat_gateways:
            add("natsrc", record, "AWS/NATGateway", "BytesInFromSource", 86400, "Sum")
            add("natdst", record, "AWS/NATGateway", "BytesInFromDestination", 86400, "Sum")
        if not queries:
            return instances, nat_gateways

        points: dict[str, dict[str, list[tuple[datetime, float]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for query_id, values in self._metric_series(queries).items():
            resource_id, kind = owners[query_id]
            points[resource_id][kind] += values

        def measured(record: ResourceRecord) -> ResourceRecord:
            return replace(record, metrics=_summarize(points.get(record.resource_id, {})))

        return [measured(r) for r in instances], [measured(r) for r in nat_gateways]

    def _metric_series(
        self, queries: list[dict[str, Any]]
    ) -> dict[str, list[tuple[datetime, float]]]:
        """Run the queries in batches of 500 and return (timestamp, value) points per query ID."""
        start = self.now - timedelta(days=self.lookback_days)
        series: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
        for offset in range(0, len(queries), METRIC_BATCH):
            pages = self._pages(
                self.cloudwatch,
                "cloudwatch",
                "GetMetricData",
                MetricDataQueries=queries[offset : offset + METRIC_BATCH],
                StartTime=start,
                EndTime=self.now,
            )
            for page in pages:
                for result in page["MetricDataResults"]:
                    series[result["Id"]] += list(
                        zip(result["Timestamps"], result["Values"], strict=True)
                    )
        return series


def _summarize(points: dict[str, list[tuple[datetime, float]]]) -> dict[str, Any]:
    """Turn raw metric points into the `metrics` fields the rules read (design section 6.3)."""
    metrics: dict[str, Any] = {}
    cpu = points.get("cpu", [])
    if cpu:
        values = [value for _, value in cpu]
        days = {timestamp.astimezone(UTC).date() for timestamp, _ in cpu}
        network = sum(v for _, v in points.get("netin", [])) + sum(
            v for _, v in points.get("netout", [])
        )
        metrics = {
            "cpu_avg_pct": round(statistics.fmean(values), 2),
            "cpu_max_pct": round(max(values), 2),
            "metric_days": len(days),
            "network_bytes_per_day": round(network / len(days)),
        }
    nat = points.get("natsrc", []) + points.get("natdst", [])
    if nat:
        metrics["bytes_processed_window"] = round(sum(v for _, v in nat))
    return metrics
