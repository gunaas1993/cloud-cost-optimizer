"""API fixtures: an app seeded with the demo data, with the clock pinned (design section 15)."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.demo import seed
from app.main import create_app
from app.services.analysis import AnalysisService
from tests.api.helpers import NOW, SAMPLES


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
