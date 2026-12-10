"""Replay the worked example in design section 18 against moto (T6.4).

The steps follow the 18.1 timeline: upload the November CUR 2.0 export, scan us-east-1,
acknowledge finding 42, get its remediation and script, run the script's effect in AWS
(backup snapshot, delete the volume), and scan again.

moto's ID generators are patched so the fake account holds the design's exact IDs, which
lets the test upload the real sample export unchanged. Rows are compared with the design
except for database IDs and times: the design's times differ by a few seconds inside one
step, so each time is checked against the step's clock instead.
"""

from datetime import UTC, datetime
from decimal import Decimal

import boto3
import moto.ec2.models.elastic_block_store as moto_ebs
import moto.ec2.models.instances as moto_instances
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from sqlalchemy import select

from app.config import Settings
from app.main import create_app
from app.models import AnalysisRun, CostLineItem, Resource
from tests.api.helpers import SAMPLES
from tests.unit.test_script import design_block
from tests.unit.test_templates import design_json

ACCOUNT = "111111111111"
REGION = "us-east-1"
VOLUME = "vol-0a1b2c3d4e5f60718"
IN_USE_VOLUME = "vol-0b2c3d4e5f6071829"
INSTANCE = "i-0c3d4e5f607182930"
BACKUP = "snap-0e1f2a3b4c5d6e7f8"
DB_FIELDS = {"id", "ingestion_id", "scan_id", "first_seen_at", "last_seen_at", "created_at"}


def at(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 12, 11, hour, minute, second, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def ids_then_random(monkeypatch, module, name: str, ids: list[str]) -> None:
    """Make moto hand out `ids` first, then fall back to its random IDs."""
    original = getattr(module, name)
    queue = iter(ids)
    monkeypatch.setattr(module, name, lambda: next(queue, None) or original())


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("MOTO_ACCOUNT_ID", ACCOUNT)
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    with mock_aws():
        ec2 = boto3.client("ec2", region_name=REGION)
        # moto loads its default AMIs, with their snapshots and volumes, on first use.
        # Load them before the patches so they don't take the design's IDs.
        ec2.describe_images(Owners=["amazon"])
        ids_then_random(monkeypatch, moto_ebs, "random_volume_id", [VOLUME, IN_USE_VOLUME])
        ids_then_random(monkeypatch, moto_ebs, "random_snapshot_id", [BACKUP])
        ids_then_random(monkeypatch, moto_instances, "random_instance_id", [INSTANCE])
        yield ec2


def create_account_state(ec2) -> None:
    """The idle volume from section 18.3, and a second volume that an instance uses."""
    tags = [{"Key": "Name", "Value": "old-build-cache"}, {"Key": "team", "Value": "ci"}]
    ec2.create_volume(
        AvailabilityZone=f"{REGION}a",
        Size=100,
        VolumeType="gp3",
        Iops=3000,
        TagSpecifications=[{"ResourceType": "volume", "Tags": tags}],
    )
    ec2.create_volume(AvailabilityZone=f"{REGION}a", Size=50, VolumeType="gp3")
    image_id = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    ec2.run_instances(
        ImageId=image_id, MinCount=1, MaxCount=1, Placement={"AvailabilityZone": f"{REGION}a"}
    )
    ec2.attach_volume(VolumeId=IN_USE_VOLUME, InstanceId=INSTANCE, Device="/dev/sdf")


def without(row: dict, fields: set[str]) -> dict:
    return {k: v for k, v in row.items() if k not in fields}


def as_json(model) -> dict:
    """A database row as section 6.4 prints it: Decimal as a string, times as ISO strings."""
    row = {c.name: getattr(model, c.name) for c in model.__table__.columns}
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in row.items()}


def scan(client: TestClient) -> dict:
    started = client.post("/api/v1/scans/aws", json={"regions": [REGION]})
    assert started.status_code == 202, started.text
    result = client.get(f"/api/v1/scans/{started.json()['id']}").json()
    assert result["status"] == "succeeded", result
    return result


def finding_for(client: TestClient, resource_id: str, status: str = "open") -> dict:
    items = client.get("/api/v1/findings", params={"status": status, "page_size": 200}).json()[
        "items"
    ]
    return next(f for f in items if f["resource_id"] == resource_id)


def test_worked_example_from_design_section_18(aws, db_url, session):
    create_account_state(aws)
    clock = Clock(at(9, 0, 5))
    app = create_app(Settings(database_url=db_url, scan_regions=[REGION]), clock=clock)
    with TestClient(app) as client:
        # Step 1, 09:00: upload the billing export. No volume is known yet, so no EBS finding.
        with (SAMPLES / "aws_cur2_2026-11.csv.gz").open("rb") as export:
            upload = client.post(
                "/api/v1/ingestions", files={"file": ("aws_cur2_2026-11.csv.gz", export)}
            )
        assert upload.status_code == 201, upload.text
        assert all(
            f["resource_id"] != VOLUME for f in client.get("/api/v1/findings").json()["items"]
        )
        line = session.scalars(
            select(CostLineItem).where(
                CostLineItem.resource_id == VOLUME,
                CostLineItem.usage_start == datetime(2026, 11, 14, tzinfo=UTC),
            )
        ).one()
        expected_line = design_json("#### `cost_line_item`")
        actual_line = as_json(line)
        actual_line["usage_start"] = line.usage_start.isoformat().replace("+00:00", "Z")
        actual_line["usage_end"] = line.usage_end.isoformat().replace("+00:00", "Z")
        assert without(actual_line, DB_FIELDS) == without(expected_line, DB_FIELDS)

        # Step 2, 09:05: scan us-east-1. Run 2 creates finding 42.
        clock.now = at(9, 5, 40)
        first_scan = scan(client)
        assert first_scan["account_id"] == ACCOUNT
        session.expire_all()
        resource = session.scalars(select(Resource).where(Resource.resource_id == VOLUME)).one()
        assert without(as_json(resource), DB_FIELDS) == without(
            design_json("#### `resource`"), DB_FIELDS
        )
        assert resource.scan_id == first_scan["id"]
        assert resource.first_seen_at == resource.last_seen_at == clock.now
        finding = finding_for(client, VOLUME)
        expected_finding = design_json("`GET /api/v1/findings/42` returns:")
        assert without(finding, DB_FIELDS) == without(expected_finding, DB_FIELDS)
        assert finding["first_seen_at"] == "2026-12-11T09:05:40Z"
        run_2 = session.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())).first()
        assert (run_2.trigger, run_2.scan_id) == ("scan", first_scan["id"])

        # Step 3, 09:20: acknowledge.
        clock.now = at(9, 20)
        acknowledged = client.patch(
            f"/api/v1/findings/{finding['id']}",
            json={"status": "acknowledged", "reason": "CI team approved removal"},
        )
        assert acknowledged.json()["status"] == "acknowledged"

        # Step 4, 09:25: open the fix and download the script.
        clock.now = at(9, 25)
        remediation = client.get(f"/api/v1/findings/{finding['id']}/remediation").json()
        assert remediation == {**design_json("### 9.1 Output shape"), "finding_id": finding["id"]}
        script = client.post(
            "/api/v1/remediation-plans", json={"finding_ids": [finding["id"]]}
        ).text
        expected_script = design_block("section 9.1, unchanged.", "bash") + "\n"
        assert script == expected_script.replace("Finding 42", f"Finding {finding['id']}").replace(
            "finding 42", f"finding {finding['id']}"
        )

        # Step 5, 09:30: the engineer's script takes the backup and deletes the volume in AWS.
        backup = aws.create_snapshot(
            VolumeId=VOLUME,
            Description="CCO backup before delete",
            TagSpecifications=[
                {"ResourceType": "snapshot", "Tags": [{"Key": "cco:backup-of", "Value": VOLUME}]}
            ],
        )
        assert backup["SnapshotId"] == BACKUP
        aws.delete_volume(VolumeId=VOLUME)

        # Step 6, 09:45: scan again. Finding 42 resolves as remediated.
        clock.now = at(9, 45, 43)
        second_scan = scan(client)
        session.expire_all()
        resolved = finding_for(client, VOLUME, status="resolved")
        assert (resolved["status"], resolved["status_reason"]) == ("resolved", "remediated")
        assert resolved["resolved_at"] == "2026-12-11T09:45:43Z"
        assert session.get(Resource, resource.id).gone is True
        snapshot = session.scalars(select(Resource).where(Resource.resource_id == BACKUP)).one()
        assert (snapshot.resource_type, snapshot.attributes["source_volume_id"]) == (
            "ebs_snapshot",
            VOLUME,
        )
        assert all(
            f["resource_id"] != BACKUP for f in client.get("/api/v1/findings").json()["items"]
        )

        run_3 = session.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())).first()
        expected_run = design_json("### 18.8")["analysis_run"]
        assert (run_3.trigger, run_3.scan_id, run_3.status) == (
            "scan",
            second_scan["id"],
            "succeeded",
        )
        assert (run_3.findings_new, run_3.findings_resolved) == (
            expected_run["findings_new"],
            expected_run["findings_resolved"],
        )
        assert run_3.findings_open == run_2.findings_open - 1
        assert run_2.total_monthly_waste - run_3.total_monthly_waste == Decimal("8.00")
        assert run_3.realized_monthly_savings - run_2.realized_monthly_savings == Decimal("8.00")
        summary = client.get("/api/v1/summary").json()
        assert summary["realized_monthly_savings"] == "8.00"
