import io
import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db import make_engine, make_sessionmaker
from app.models import AnalysisRun, Finding
from app.rules.context import RuleThresholds
from app.services import analysis as analysis_module
from app.services.analysis import AnalysisInProgress, AnalysisService
from app.services.ingestion import IngestionService

NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)


@pytest.fixture
def factory(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    engine.dispose()


def clock():
    return NOW


def vol(rid, state="available", size=100):
    return {
        "resource_id": rid,
        "resource_type": "ebs_volume",
        "state": state,
        "size_gb": size,
        "region": "us-east-1",
        "attributes": {"volume_type": "gp3"},
    }


def load_inventory(factory, resources, thresholds=None):
    payload = json.dumps(
        {
            "schema_version": "1.0",
            "provider": "aws",
            "account_id": "111111111111",
            "resources": resources,
        }
    ).encode()
    analysis = AnalysisService(factory, clock, thresholds)
    with factory() as session:
        IngestionService(session, analysis, clock, 50).ingest(
            io.BytesIO(payload), "inv.json", force=True, auto_analyze=False
        )
    return analysis.run("manual")


def findings(factory):
    with factory() as session:
        return {f.resource_key: f for f in session.scalars(select(Finding))}


def set_status(factory, key, status, reason=None):
    with factory() as session:
        finding = session.scalar(select(Finding).where(Finding.resource_key == key))
        finding.status = status
        finding.status_reason = reason
        session.commit()


def test_new_finding_is_open_with_cost_basis(factory):
    run = load_inventory(factory, [vol("vol-1"), vol("vol-2", "in-use")])
    assert run.status == "succeeded"
    assert run.findings_new == 1
    assert run.findings_open == 1
    assert run.total_monthly_waste == Decimal("8.00")
    assert run.params["billing_window_days"] == 30
    finding = findings(factory)["vol-1"]
    assert finding.status == "open"
    assert finding.cost_source == "estimate"
    assert finding.severity == "low"
    assert finding.evidence[-1] == {
        "label": "Cost basis",
        "value": "us-east-1 list price: 0.08 USD per GB-month x 100 GB",
    }
    assert finding.last_run_id == run.id


def test_removed_resource_resolves_as_remediated(factory):
    load_inventory(factory, [vol("vol-1"), vol("vol-2")])
    run = load_inventory(factory, [vol("vol-2")])  # vol-1 is gone from the snapshot
    rows = findings(factory)
    assert rows["vol-1"].status == "resolved"
    assert rows["vol-1"].status_reason == "remediated"
    assert rows["vol-1"].resolved_at == NOW
    assert rows["vol-2"].status == "open"
    assert run.findings_resolved == 1
    assert run.realized_monthly_savings == Decimal("8.00")
    assert run.total_monthly_waste == Decimal("8.00")


def test_resource_that_no_longer_matches_resolves_as_remediated(factory):
    load_inventory(factory, [vol("vol-1")])
    load_inventory(factory, [vol("vol-1", "in-use")])
    assert findings(factory)["vol-1"].status_reason == "remediated"


def test_deleted_data_resolves_as_data_removed(factory):
    load_inventory(factory, [vol("vol-1")])
    with factory() as session:
        from app.models import Ingestion

        for ingestion in session.scalars(select(Ingestion)):
            session.delete(ingestion)
        session.commit()
    run = AnalysisService(factory, clock).run("manual")
    finding = findings(factory)["vol-1"]
    assert finding.status == "resolved"
    assert finding.status_reason == "data_removed"
    assert run.realized_monthly_savings == Decimal("0.00")


def test_suppressed_and_acknowledged_keep_their_status(factory):
    load_inventory(factory, [vol("vol-1"), vol("vol-2")])
    set_status(factory, "vol-1", "suppressed", "kept for audit")
    set_status(factory, "vol-2", "acknowledged")
    run = load_inventory(factory, [vol("vol-1"), vol("vol-2")])
    rows = findings(factory)
    assert rows["vol-1"].status == "suppressed"
    assert rows["vol-1"].status_reason == "kept for audit"
    assert rows["vol-2"].status == "acknowledged"
    assert run.findings_open == 1  # suppressed findings do not count as waste
    assert run.findings_new == 0


def test_resolved_finding_that_comes_back_is_open(factory):
    load_inventory(factory, [vol("vol-1")])
    load_inventory(factory, [vol("vol-1", "in-use")])
    load_inventory(factory, [vol("vol-1")])
    finding = findings(factory)["vol-1"]
    assert finding.status == "open"
    assert finding.status_reason is None
    assert finding.resolved_at is None


def test_findings_of_disabled_rules_keep_their_status(factory):
    load_inventory(factory, [vol("vol-1")])
    disabled = RuleThresholds(rules_disabled=("AWS-EBS-UNATTACHED",))
    run = load_inventory(factory, [vol("vol-1")], thresholds=disabled)
    assert findings(factory)["vol-1"].status == "open"
    assert run.findings_resolved == 0
    assert run.params["rules_disabled"] == ["AWS-EBS-UNATTACHED"]


def test_a_second_run_is_refused_while_one_holds_the_lock(factory):
    assert analysis_module._LOCK.acquire(blocking=False)
    try:
        with pytest.raises(AnalysisInProgress):
            AnalysisService(factory, clock).run("manual")
    finally:
        analysis_module._LOCK.release()


def test_a_failing_run_is_stored_as_failed(factory, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(analysis_module, "evaluate_all", broken)
    run = AnalysisService(factory, clock).run("manual")
    assert run.status == "failed"
    assert run.error == "RuntimeError: boom"
    with factory() as session:
        assert session.scalars(select(AnalysisRun.status)).all() == ["failed"]


def test_cost_window_counts_rows_that_overlap_it(session):
    """A monthly row that starts before the 30-day window still counts (design 8.4)."""
    from datetime import timedelta

    from app.models import CostLineItem, Ingestion
    from app.rules.context import CostIndex

    ingestion = Ingestion(
        filename="cur.csv", source_type="aws_cur2", provider="aws", sha256="a" * 64
    )
    session.add(ingestion)
    session.flush()
    end = datetime(2026, 12, 1, tzinfo=UTC)

    def row(key, start, amount):
        return CostLineItem(
            ingestion_id=ingestion.id,
            provider="aws",
            account_id="111111111111",
            usage_start=start,
            usage_end=end if key != "vol-old" else start + timedelta(days=1),
            service="AmazonEC2",
            usage_type="EBS:VolumeUsage.gp3",
            resource_id=key,
            resource_key=key,
            region="us-east-1",
            quantity=Decimal("1"),
            cost=Decimal(amount),
            currency="USD",
            charge_type="usage",
        )

    session.add_all(
        [
            row("vol-monthly", end - timedelta(days=31), "8.00"),  # 31-day row: overlaps
            row("vol-old", end - timedelta(days=60), "5.00"),  # ended before the window
        ]
    )
    session.flush()
    index = CostIndex.build(session, 30)
    assert [(e.resource_key, e.cost) for e in index.entries] == [("vol-monthly", Decimal("8"))]
