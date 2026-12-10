from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import alembic_config, normalize_url
from app.models import (
    AnalysisRun,
    CostLineItem,
    Finding,
    Ingestion,
    Resource,
    Scan,
)

T0 = datetime(2026, 11, 14, tzinfo=UTC)
T1 = datetime(2026, 11, 15, tzinfo=UTC)


def test_create_and_read_each_table(session):
    ingestion = Ingestion(filename="f.csv", source_type="aws_cur2", provider="aws", sha256="a" * 64)
    scan = Scan(provider="aws", account_id="111111111111", regions=["us-east-1"])
    session.add_all([ingestion, scan])
    session.flush()
    session.add(
        CostLineItem(
            ingestion_id=ingestion.id,
            provider="aws",
            account_id="111111111111",
            usage_start=T0,
            usage_end=T1,
            service="AmazonEC2",
            usage_type="USE1-EBS:VolumeUsage.gp3",
            resource_id="vol-1",
            resource_key="vol-1",
            region="us-east-1",
            quantity=Decimal("3.333333"),
            unit="GB-Mo",
            cost=Decimal("0.266667"),
            currency="USD",
            charge_type="usage",
            tags={"team": "ci"},
        )
    )
    session.add(
        Resource(
            provider="aws",
            account_id="111111111111",
            resource_key="vol-1",
            resource_id="vol-1",
            resource_type="ebs_volume",
            region="us-east-1",
            state="available",
            size_gb=100,
            attributes={"volume_type": "gp3"},
            source="scan",
            scan_id=scan.id,
        )
    )
    run = AnalysisRun(trigger="scan", scan_id=scan.id, params={"billing_window_days": 30})
    session.add(run)
    session.flush()
    session.add(
        Finding(
            fingerprint="aws:111111111111:vol-1:AWS-EBS-UNATTACHED",
            rule_id="AWS-EBS-UNATTACHED",
            category="unattached_storage",
            provider="aws",
            account_id="111111111111",
            region="us-east-1",
            resource_key="vol-1",
            resource_id="vol-1",
            resource_type="ebs_volume",
            title="Unattached gp3 volume, 100 GB",
            severity="low",
            confidence="high",
            monthly_cost=Decimal("8.00"),
            cost_source="billing",
            evidence=[{"label": "State", "value": "available"}],
            recommended_action="Snapshot, then delete the volume",
            last_run_id=run.id,
        )
    )
    session.commit()
    session.expire_all()

    line = session.scalars(select(CostLineItem)).one()
    assert line.cost == Decimal("0.266667")
    assert line.usage_start == T0
    assert line.usage_start.tzinfo is not None
    assert line.tags == {"team": "ci"}
    assert session.scalars(select(Resource)).one().attributes == {"volume_type": "gp3"}
    assert session.scalars(select(Scan)).one().regions == ["us-east-1"]
    assert session.scalars(select(AnalysisRun)).one().status == "running"
    finding = session.scalars(select(Finding)).one()
    assert finding.monthly_cost == Decimal("8.00")
    assert finding.status == "open"
    assert session.scalars(select(Ingestion)).one().status == "pending"


def test_deleting_an_ingestion_cascades_to_its_rows(session):
    ingestion = Ingestion(filename="f.csv", source_type="aws_cur2", provider="aws", sha256="b" * 64)
    session.add(ingestion)
    session.flush()
    session.add(
        CostLineItem(
            ingestion_id=ingestion.id,
            provider="aws",
            account_id="1",
            usage_start=T0,
            usage_end=T1,
            service="s",
            usage_type="u",
            quantity=Decimal(1),
            cost=Decimal(1),
            currency="USD",
            charge_type="usage",
            tags={},
        )
    )
    session.commit()
    session.delete(ingestion)
    session.commit()
    assert session.scalars(select(CostLineItem)).all() == []


def test_sha256_is_unique(session):
    session.add(Ingestion(filename="a", source_type="focus", sha256="c" * 64))
    session.add(Ingestion(filename="b", source_type="focus", sha256="c" * 64))
    with pytest.raises(IntegrityError):
        session.commit()


def test_naive_datetimes_are_refused(session):
    session.add(Scan(provider="aws", started_at=datetime(2026, 1, 1)))
    with pytest.raises(Exception, match="naive datetime"):
        session.commit()


def test_postgres_urls_use_psycopg():
    assert normalize_url("postgresql://u:p@db/cco") == "postgresql+psycopg://u:p@db/cco"
    assert normalize_url("postgres://u:p@db/cco") == "postgresql+psycopg://u:p@db/cco"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"
    assert alembic_config("sqlite:///x.db").get_main_option("script_location").endswith("alembic")


def test_migrations_match_the_models(db_url):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from app.models import Base

    engine = create_engine(db_url)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()
    assert diff == []
