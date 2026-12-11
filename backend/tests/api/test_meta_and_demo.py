"""GET /api/v1/meta, POST /api/v1/demo/seed, and GET /readyz (T4.3, R6.4, R8.3)."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from tests.api.helpers import NOW


def make_client(db_url, **overrides) -> TestClient:
    return TestClient(create_app(Settings(database_url=db_url, **overrides), clock=lambda: NOW))


def test_meta_reports_version_formats_and_flags(db_url):
    with make_client(db_url, demo_mode=True, scan_regions=["eu-north-1", "us-east-1"]) as client:
        body = client.get("/api/v1/meta").json()
    assert body == {
        "version": "0.1.0",
        "demo_mode": True,
        "api_key_required": False,
        "source_types": ["aws_cur_legacy", "aws_cur2", "focus", "azure_export", "inventory"],
        "max_upload_mb": 50,
        "scan_regions": ["eu-north-1", "us-east-1"],
    }


def test_demo_seed_loads_the_samples_and_runs_analysis(db_url):
    with make_client(db_url, demo_mode=True) as client:
        first = client.post("/api/v1/demo/seed")
        again = client.post("/api/v1/demo/seed")
        summary = client.get("/api/v1/summary").json()
        ingestions = client.get("/api/v1/ingestions").json()
    assert first.status_code == 201
    run = first.json()
    assert (run["trigger"], run["status"], run["findings_new"]) == ("demo", "succeeded", 19)
    assert run["total_monthly_waste"] == "416.48"
    assert again.status_code == 201
    assert (again.json()["findings_new"], again.json()["findings_open"]) == (0, 19)
    assert summary["open_findings"] == 19
    assert ingestions["total"] == 4


def test_demo_seed_is_404_when_demo_mode_is_off(db_url):
    with make_client(db_url, demo_mode=False) as client:
        response = client.post("/api/v1/demo/seed")
        meta = client.get("/api/v1/meta").json()
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "CCO_DEMO_MODE" in response.json()["error"]["message"]
    assert meta["demo_mode"] is False


def test_demo_seed_reports_a_missing_sample(db_url, tmp_path):
    with make_client(db_url, demo_mode=True, samples_dir=str(tmp_path)) as client:
        response = client.post("/api/v1/demo/seed")
    assert response.status_code == 404
    assert "aws_cur2_2026-11.csv.gz" in response.json()["error"]["message"]


def test_readyz_with_a_working_database(client):
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readyz_with_a_broken_database(client):
    # Close the real engine's pooled connections first; shutdown disposes only the replacement.
    client.app.state.engine.dispose()
    client.app.state.engine = make_engine("sqlite:////nonexistent-dir/cco.db")
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["error"] == {
        "code": "unavailable",
        "message": "The database is not reachable.",
        "details": None,
    }
    assert client.get("/healthz").status_code == 200
