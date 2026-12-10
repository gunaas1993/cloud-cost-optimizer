import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import make_engine, make_sessionmaker, run_migrations
from app.main import create_app


@pytest.fixture(scope="session")
def migrated_template(tmp_path_factory) -> Path:
    """Run the Alembic migrations once. Each test copies the resulting file."""
    path = tmp_path_factory.mktemp("template") / "template.db"
    run_migrations(f"sqlite:///{path}")
    return path


@pytest.fixture
def db_url(tmp_path, migrated_template) -> str:
    path = tmp_path / "test.db"
    shutil.copy(migrated_template, path)
    return f"sqlite:///{path}"


@pytest.fixture
def settings(db_url) -> Settings:
    return Settings(database_url=db_url, demo_mode=True)


@pytest.fixture
def session(db_url) -> Session:
    engine = make_engine(db_url)
    with make_sessionmaker(engine)() as db_session:
        yield db_session
    engine.dispose()


@pytest.fixture
def client(settings) -> TestClient:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
