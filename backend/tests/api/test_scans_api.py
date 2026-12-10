"""POST /scans/aws, GET /scans, GET /scans/{id} with a stub collector (T6.2, R2.2 to R2.6)."""

import threading
import time

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.ingest.records import ResourceRecord
from app.main import create_app
from app.models import AnalysisRun, Resource, Scan
from app.scanners.aws import ScanError, ScanResult
from app.services.analysis import _LOCK
from tests.api.helpers import NOW

ACCOUNT = "111111111111"


def volume(volume_id: str, region: str = "eu-north-1", state: str = "available") -> ResourceRecord:
    return ResourceRecord(
        provider="aws",
        account_id=ACCOUNT,
        resource_key=volume_id,
        resource_id=volume_id,
        resource_type="ebs_volume",
        region=region,
        state=state,
        size_gb=10,
        attributes={"volume_type": "gp3"},
    )


class StubCollector:
    """Returns the queued results in order, or raises them if they are exceptions."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, regions, *, now, lookback_days):
        self.calls.append((regions, now, lookback_days))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def make_client(db_url, collector, regions=("eu-north-1", "us-east-1")) -> TestClient:
    app = create_app(Settings(database_url=db_url, scan_regions=list(regions)), clock=lambda: NOW)
    app.state.scan_collector = collector
    return TestClient(app)


def test_scan_runs_in_the_background_and_starts_an_analysis(db_url, session):
    collector = StubCollector(
        ScanResult(ACCOUNT, [volume("vol-1"), volume("vol-2", state="in-use")])
    )
    with make_client(db_url, collector) as client:
        started = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1", "eu-north-1"]})
        assert started.status_code == 202
        assert started.json()["status"] == "queued"
        assert started.json()["regions"] == ["eu-north-1"]
        scan = client.get(f"/api/v1/scans/{started.json()['id']}").json()
    assert scan == {
        "id": started.json()["id"],
        "provider": "aws",
        "account_id": ACCOUNT,
        "regions": ["eu-north-1"],
        "status": "succeeded",
        "resources_found": 2,
        "error": None,
        "started_at": "2026-12-11T09:00:00Z",
        "finished_at": "2026-12-11T09:00:00Z",
    }
    assert collector.calls == [(["eu-north-1"], NOW, 14)]
    run = session.scalars(select(AnalysisRun)).one()
    assert (run.trigger, run.scan_id, run.findings_new) == ("scan", scan["id"], 1)


def test_rescan_marks_unseen_resources_gone_in_scanned_regions_only(db_url, session):
    collector = StubCollector(
        ScanResult(ACCOUNT, [volume("vol-1"), volume("vol-us", region="us-east-1")]),
        ScanResult(ACCOUNT, []),
    )
    with make_client(db_url, collector) as client:
        client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1", "us-east-1"]})
        client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]})
    gone = {r.resource_id: r.gone for r in session.scalars(select(Resource))}
    assert gone == {"vol-1": True, "vol-us": False}


def test_permission_error_fails_the_scan_without_an_analysis(db_url, session):
    message = "AccessDenied: ec2:DescribeVolumes in eu-north-1. Add it to the CCO read-only policy."
    with make_client(db_url, StubCollector(ScanError(message))) as client:
        scan_id = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]}).json()["id"]
        scan = client.get(f"/api/v1/scans/{scan_id}").json()
    assert (scan["status"], scan["error"]) == ("failed", message)
    assert session.scalars(select(AnalysisRun)).all() == []


def test_unexpected_error_fails_the_scan_with_a_generic_message(db_url):
    with make_client(db_url, StubCollector(RuntimeError("boom"))) as client:
        scan_id = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]}).json()["id"]
        scan = client.get(f"/api/v1/scans/{scan_id}").json()
    assert scan["status"] == "failed"
    assert scan["error"] == "The scan failed unexpectedly. The server log has the details."


def test_regions_must_be_enabled(db_url):
    with make_client(db_url, StubCollector(), regions=["eu-north-1"]) as client:
        response = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1", "ap-south-1"]})
        empty = client.post("/api/v1/scans/aws", json={"regions": []})
    assert response.status_code == 422
    assert response.json()["error"] == {
        "code": "region_not_allowed",
        "message": "These regions are not enabled for scanning: ap-south-1.",
        "details": {"allowed": ["eu-north-1"], "rejected": ["ap-south-1"]},
    }
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "validation_error"


def test_list_and_404(db_url):
    collector = StubCollector(ScanResult(ACCOUNT, []), ScanResult(ACCOUNT, []))
    with make_client(db_url, collector) as client:
        first = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]}).json()["id"]
        second = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]}).json()["id"]
        listing = client.get("/api/v1/scans").json()
        missing = client.get("/api/v1/scans/9999")
    assert [s["id"] for s in listing["items"]] == [second, first]
    assert listing["total"] == 2
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_a_scan_left_running_by_a_restart_is_failed_at_startup(db_url, session):
    session.add(Scan(provider="aws", regions=["eu-north-1"], status="running"))
    session.commit()
    with make_client(db_url, StubCollector()) as client:
        scan = client.get("/api/v1/scans").json()["items"][0]
    assert scan["status"] == "failed"
    assert scan["error"] == "The server restarted before the scan finished. Start the scan again."
    assert scan["finished_at"] == "2026-12-11T09:00:00Z"


def test_scan_waits_for_a_running_analysis_and_succeeds_after_its_own(db_url, session):
    collector = StubCollector(ScanResult(ACCOUNT, [volume("vol-1")]))
    hold = threading.Thread(target=lambda: (time.sleep(0.3), _LOCK.release()))
    with make_client(db_url, collector) as client:
        _LOCK.acquire()
        hold.start()
        scan = client.post("/api/v1/scans/aws", json={"regions": ["eu-north-1"]}).json()
        hold.join()
        result = client.get(f"/api/v1/scans/{scan['id']}").json()
    assert result["status"] == "succeeded"
    runs = session.scalars(select(AnalysisRun).where(AnalysisRun.scan_id == scan["id"])).all()
    assert [r.trigger for r in runs] == ["scan"]
