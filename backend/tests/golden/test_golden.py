"""Golden test (design 15): the demo seed produces exactly samples/EXPECTED_FINDINGS.md."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import Settings
from app.db import make_engine, make_sessionmaker
from app.demo import seed
from app.main import create_app
from app.models import Finding
from app.services.analysis import AnalysisService

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)
ROW = re.compile(
    r"^\| (\d+) \| (\S+) \| (\w+) \| `([^`]+)` \| (\S+) \| ([\d.]+) \| (\w+) \| (\w+) \|$"
)

# Rules cut under the priority rules are listed here and marked skipped in the file.
SKIPPED_RULES: set[str] = set()


def expected_rows():
    text = (SAMPLES / "EXPECTED_FINDINGS.md").read_text()
    block = text.split("<!-- expected-findings:start -->")[1].split(
        "<!-- expected-findings:end -->"
    )[0]
    rows = [ROW.match(line) for line in block.strip().splitlines()[2:]]
    assert all(rows), "every table row must parse"
    total = Decimal(re.search(r"(\d+) findings, ([\d.]+) USD per month", text).group(2))
    return [m.groups()[1:] for m in rows if m.group(2) not in SKIPPED_RULES], total


@pytest.fixture
def seeded(db_url):
    engine = make_engine(db_url)
    factory = make_sessionmaker(engine)
    with factory() as session:
        run = seed(session, AnalysisService(factory, lambda: NOW), lambda: NOW, SAMPLES)
    with factory() as session:
        rows = session.scalars(select(Finding)).all()
    engine.dispose()
    return run, rows


def test_demo_seed_matches_expected_findings(seeded):
    run, findings = seeded
    expected, total = expected_rows()
    actual = sorted(
        (
            f.rule_id,
            f.provider,
            f.resource_id,
            f.region,
            f"{f.monthly_cost:.2f}",
            f.cost_source,
            f.severity,
        )
        for f in findings
    )
    assert actual == sorted(expected)
    assert all(f.status == "open" for f in findings)
    assert run.status == "succeeded"
    assert run.trigger == "demo"
    assert run.findings_new == len(expected)
    assert run.findings_open == len(expected)
    assert run.total_monthly_waste == total


def test_worked_example_finding_matches_design(seeded):
    _, findings = seeded
    finding = next(f for f in findings if f.resource_id == "vol-0a1b2c3d4e5f60718")
    assert finding.fingerprint == "aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED"
    assert finding.title == "Unattached gp3 volume, 100 GB"
    assert finding.resource_name == "old-build-cache"
    assert finding.evidence == [
        {"label": "State", "value": "available"},
        {"label": "Size", "value": "100 GB"},
        {"label": "Volume type", "value": "gp3"},
        {"label": "Cost basis", "value": "8.00 USD billed over 30 days"},
    ]


def test_seeding_twice_changes_nothing(db_url):
    engine = make_engine(db_url)
    factory = make_sessionmaker(engine)
    for _ in range(2):
        with factory() as session:
            run = seed(session, AnalysisService(factory, lambda: NOW), lambda: NOW, SAMPLES)
    expected, total = expected_rows()
    assert run.findings_new == 0
    assert run.findings_open == len(expected)
    assert run.total_monthly_waste == total
    engine.dispose()


def test_golden_through_the_app_clock(db_url):
    app = create_app(Settings(database_url=db_url, demo_mode=True), clock=lambda: NOW)
    with TestClient(app):
        factory = app.state.sessionmaker
        with factory() as session:
            run = seed(session, AnalysisService(factory, app.state.clock), app.state.clock, SAMPLES)
    assert run.total_monthly_waste == expected_rows()[1]
