"""Serving the built dashboard with the client-side route fallback (T5.6, design section 11.4)."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

INDEX = "<!doctype html><title>CCO</title>"


@pytest.fixture
def dashboard(db_url, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX)
    (dist / "assets" / "index-abc123.js").write_text("console.log('cco')")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside the dashboard")
    with TestClient(create_app(Settings(database_url=db_url, static_dir=str(dist)))) as client:
        yield client


@pytest.mark.parametrize("path", ["/", "/findings", "/findings?id=42", "/data-sources/x/y"])
def test_client_routes_get_index_html(dashboard, path):
    response = dashboard.get(path)
    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["cache-control"] == "no-cache"


def test_files_are_served_and_hashed_assets_cached(dashboard):
    asset = dashboard.get("/assets/index-abc123.js")
    assert asset.text == "console.log('cco')"
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert dashboard.get("/favicon.svg").headers["cache-control"] == "no-cache"


def test_files_outside_the_dashboard_are_never_served(dashboard):
    for path in ("/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt"):
        assert "outside" not in dashboard.get(path).text


def test_api_paths_keep_their_json_errors(dashboard):
    for path in ("/api", "/api/v1/nope"):
        response = dashboard.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert dashboard.get("/healthz").json() == {"status": "ok"}
    assert dashboard.get("/openapi.json").status_code == 200


def test_without_a_build_only_the_api_is_served(db_url, tmp_path):
    settings = Settings(database_url=db_url, static_dir=str(tmp_path / "missing"))
    with TestClient(create_app(settings)) as client:
        assert client.get("/").status_code == 404
        assert client.get("/healthz").status_code == 200
