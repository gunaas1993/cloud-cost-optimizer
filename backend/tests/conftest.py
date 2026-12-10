import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.config import Settings
from app.db import make_engine, make_sessionmaker, normalize_url, run_migrations
from app.main import create_app

# Tests never serve a built dashboard, whether or not frontend/dist exists on this machine.
# Tests of the dashboard route pass their own static_dir (tests/api/test_static.py).
os.environ["CCO_STATIC_DIR"] = "/nonexistent/cco-dashboard"

# Set CCO_TEST_DATABASE_URL to a PostgreSQL server URL to run the suite on PostgreSQL (N5).
# Each test then gets its own database, copied from one migrated template.
PG_URL = os.environ.get("CCO_TEST_DATABASE_URL")
PG_TEMPLATE = "cco_test_template"


def pg_url(database: str) -> str:
    return make_url(normalize_url(PG_URL)).set(database=database).render_as_string(False)


def pg_admin(statement: str) -> None:
    engine = create_engine(normalize_url(PG_URL), isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with engine.connect() as connection:
        connection.execute(text(statement))
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_template(tmp_path_factory) -> Iterator[Path | str]:
    """Run the Alembic migrations once. Each test copies the result."""
    if PG_URL:
        pg_admin(f"DROP DATABASE IF EXISTS {PG_TEMPLATE} WITH (FORCE)")
        pg_admin(f"CREATE DATABASE {PG_TEMPLATE}")
        run_migrations(pg_url(PG_TEMPLATE))
        yield PG_TEMPLATE
        pg_admin(f"DROP DATABASE IF EXISTS {PG_TEMPLATE} WITH (FORCE)")
        return
    path = tmp_path_factory.mktemp("template") / "template.db"
    run_migrations(f"sqlite:///{path}")
    yield path


@pytest.fixture
def db_url(tmp_path, migrated_template) -> Iterator[str]:
    if PG_URL:
        name = f"cco_test_{uuid.uuid4().hex[:12]}"
        pg_admin(f"CREATE DATABASE {name} TEMPLATE {migrated_template}")
        yield pg_url(name)
        pg_admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        return
    path = tmp_path / "test.db"
    shutil.copy(migrated_template, path)
    yield f"sqlite:///{path}"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """Tests see only the settings they pass: no CCO_* variables from the shell, no .env file."""
    for name in list(os.environ):
        if name.startswith("CCO_") and name not in ("CCO_STATIC_DIR", "CCO_TEST_DATABASE_URL"):
            monkeypatch.delenv(name)
    monkeypatch.setitem(Settings.model_config, "env_file", None)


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
