from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.demo import seed
from app.main import create_app
from app.services.analysis import AnalysisService

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)
F = "/api/v1/findings"


@pytest.fixture
def seeded(db_url):
    app = create_app(Settings(database_url=db_url, demo_mode=True), clock=lambda: NOW)
    with TestClient(app) as client:
        with app.state.sessionmaker() as session:
            seed(
                session,
                AnalysisService(app.state.sessionmaker, app.state.clock),
                app.state.clock,
                SAMPLES,
            )
        yield client


def items(client, **params):
    response = client.get(F, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_default_listing_sorts_by_cost_descending(seeded):
    page = items(seeded)
    assert page["total"] == 19
    costs = [Decimal(i["monthly_cost"]) for i in page["items"]]
    assert costs == sorted(costs, reverse=True)
    top = page["items"][0]
    assert top["rule_id"] == "AWS-EC2-IDLE"
    assert top["monthly_cost"] == "138.24"
    assert top["rule_title"] == "Idle EC2 instance"
    assert "resource_key" not in top


@pytest.mark.parametrize(
    ("params", "total"),
    [
        ({"provider": "aws"}, 14),
        ({"provider": "azure"}, 5),
        ({"rule_id": "AWS-SNAPSHOT-ORPHANED"}, 4),
        ({"status": "open"}, 19),
        ({"status": ["acknowledged", "suppressed"]}, 0),
        ({"region": "eu-west-1"}, 3),
        ({"account_id": "00000000-0000-0000-0000-000000000001"}, 5),
        ({"min_cost": "20"}, 5),
        ({"q": "OLD-BUILD"}, 1),
        ({"q": "vol-0d4e5f"}, 1),
        ({"provider": "aws", "min_cost": "10"}, 6),
    ],
)
def test_filters(seeded, params, total):
    assert items(seeded, **params)["total"] == total


@pytest.mark.parametrize(
    "sort",
    [
        "monthly_cost",
        "-monthly_cost",
        "first_seen_at",
        "-last_seen_at",
        "rule_id",
        "-rule_id",
        "provider",
        "region",
        "status",
        "resource_id",
    ],
)
def test_each_sort_key(seeded, sort):
    page = items(seeded, sort=sort, page_size=200)
    key = sort.lstrip("-")
    values = [i[key] if key != "monthly_cost" else Decimal(i[key]) for i in page["items"]]
    values = [v if v is not None else "" for v in values]
    assert values == sorted(values, reverse=sort.startswith("-"))


def test_bad_sort_and_paging_limits(seeded):
    bad = seeded.get(F, params={"sort": "severity"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_sort"
    assert seeded.get(F, params={"page_size": 201}).status_code == 422
    assert seeded.get(F, params={"status": "deleted"}).status_code == 422
    first = items(seeded, page=1, page_size=5)
    last = items(seeded, page=4, page_size=5)
    assert len(first["items"]) == 5
    assert len(last["items"]) == 4
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in last["items"]})
    assert items(seeded, page=9)["items"] == []


def finding_id(client, resource_id):
    return next(
        i["id"] for i in items(client, page_size=200)["items"] if i["resource_id"] == resource_id
    )


def test_get_one_and_404(seeded):
    fid = finding_id(seeded, "vol-0a1b2c3d4e5f60718")
    body = seeded.get(f"{F}/{fid}").json()
    assert body["fingerprint"] == "aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED"
    assert body["evidence"][-1] == {"label": "Cost basis", "value": "8.00 USD billed over 30 days"}
    assert body["first_seen_at"] == "2026-12-11T09:00:00Z"
    assert seeded.get(f"{F}/9999").status_code == 404


def test_patch_lifecycle_and_validation(seeded):
    fid = finding_id(seeded, "vol-0a1b2c3d4e5f60718")
    url = f"{F}/{fid}"
    ack = seeded.patch(url, json={"status": "acknowledged", "reason": "CI team approved removal"})
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert ack.json()["status_reason"] == "CI team approved removal"

    missing = seeded.patch(url, json={"status": "suppressed"})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "reason_required"
    blank = seeded.patch(url, json={"status": "suppressed", "reason": "   "})
    assert blank.status_code == 422

    sup = seeded.patch(url, json={"status": "suppressed", "reason": "Kept for legal hold"})
    assert sup.json()["status"] == "suppressed"
    assert seeded.patch(url, json={"status": "acknowledged"}).json()["error"]["code"] == (
        "invalid_transition"
    )
    reopened = seeded.patch(url, json={"status": "open"})
    assert reopened.json()["status"] == "open"
    assert reopened.json()["status_reason"] is None

    assert seeded.patch(url, json={"status": "resolved"}).status_code == 422
    assert seeded.patch(f"{F}/9999", json={"status": "open"}).status_code == 404


def test_patched_status_survives_a_new_run(seeded):
    fid = finding_id(seeded, "vol-0a1b2c3d4e5f60718")
    seeded.patch(f"{F}/{fid}", json={"status": "suppressed", "reason": "legal hold"})
    run = seeded.post("/api/v1/analyses")
    assert run.status_code == 201
    assert run.json()["findings_open"] == 18
    assert run.json()["total_monthly_waste"] == "408.48"
    assert seeded.get(f"{F}/{fid}").json()["status"] == "suppressed"


def test_summary_matches_the_golden_data(seeded):
    body = seeded.get("/api/v1/summary").json()
    assert body["currency"] == "USD"
    assert body["total_monthly_waste"] == "416.48"
    assert body["annual_waste"] == "4997.76"
    assert body["open_findings"] == 19
    assert body["resolved_findings"] == 0
    assert body["realized_monthly_savings"] == "0.00"
    providers = {i["key"]: i for i in body["by_provider"]}
    assert providers["aws"] == {"key": "aws", "monthly_cost": "296.40", "count": 14}
    assert providers["azure"] == {"key": "azure", "monthly_cost": "120.08", "count": 5}
    categories = {i["key"]: i["count"] for i in body["by_category"]}
    assert categories == {
        "unattached_storage": 5,
        "idle_compute": 3,
        "unused_network": 5,
        "stale_backup": 5,
        "idle_load_balancer": 1,
    }
    assert sum(Decimal(i["monthly_cost"]) for i in body["by_region"]) == Decimal("416.48")
    assert len(body["by_account"]) == 2
    assert len(body["top_findings"]) == 10
    assert body["top_findings"][0]["monthly_cost"] == "138.24"
    assert body["last_analysis"]["trigger"] == "demo"


def test_summary_counts_acknowledged_but_not_suppressed(seeded):
    ids = [i["id"] for i in items(seeded, provider="azure")["items"]]
    seeded.patch(f"{F}/{ids[0]}", json={"status": "acknowledged"})
    seeded.patch(f"{F}/{ids[1]}", json={"status": "suppressed", "reason": "x"})
    body = seeded.get("/api/v1/summary").json()
    assert body["open_findings"] == 18


def test_empty_summary(client):
    body = client.get("/api/v1/summary").json()
    assert body["total_monthly_waste"] == "0.00"
    assert body["top_findings"] == []
    assert body["last_analysis"] is None


def test_rules_endpoint(seeded):
    rules = {r["id"]: r for r in seeded.get("/api/v1/rules").json()}
    assert len(rules) == 11
    idle = rules["AWS-EC2-IDLE"]
    assert idle["thresholds"] == {
        "ec2_idle_cpu_avg_pct": 5,
        "ec2_idle_cpu_max_pct": 15,
        "ec2_idle_lookback_days": 14,
        "ec2_idle_min_days": 7,
        "billing_window_days": 30,
    }
    assert idle["enabled"] is True
    assert idle["open_findings"] == 1
    assert rules["AWS-SNAPSHOT-ORPHANED"]["open_findings"] == 4


def test_rules_endpoint_shows_thresholds_in_effect(db_url):
    settings = Settings(
        database_url=db_url, rule_ec2_idle_cpu_avg_pct=50, rules_disabled=["AWS-NAT-IDLE"]
    )
    with TestClient(create_app(settings)) as client:
        rules = {r["id"]: r for r in client.get("/api/v1/rules").json()}
    assert rules["AWS-EC2-IDLE"]["thresholds"]["ec2_idle_cpu_avg_pct"] == 50
    assert rules["AWS-NAT-IDLE"]["enabled"] is False


def test_cost_trend(seeded):
    body = seeded.get("/api/v1/costs/trend", params={"group_by": "service", "days": 30}).json()
    assert body["group_by"] == "service"
    dates = {p["date"] for p in body["points"]}
    assert len(dates) == 30
    assert min(dates) == "2026-11-01"
    keys = {p["key"] for p in body["points"]}
    assert {"AmazonEC2", "AWSELB", "Storage", "Virtual Machines"} <= keys
    short = seeded.get("/api/v1/costs/trend", params={"days": 7}).json()
    assert len({p["date"] for p in short["points"]}) == 7
    assert seeded.get("/api/v1/costs/trend", params={"group_by": "region"}).status_code == 422


def test_cost_trend_without_data(client):
    assert client.get("/api/v1/costs/trend").json() == {"group_by": "service", "points": []}


def test_analyses_list(seeded):
    seeded.post("/api/v1/analyses")
    page = seeded.get("/api/v1/analyses").json()
    assert page["total"] == 2
    assert page["items"][0]["trigger"] == "manual"
    assert page["items"][1]["trigger"] == "demo"
    assert page["items"][1]["total_monthly_waste"] == "416.48"
