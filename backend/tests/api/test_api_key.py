"""Optional API key (T4.4, R6.5)."""

import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

KEY = "test-key-7f3a"


@pytest.fixture
def keyed(db_url):
    with TestClient(create_app(Settings(database_url=db_url, api_key=KEY))) as client:
        yield client


@pytest.mark.parametrize(
    ("headers", "status", "message"),
    [
        ({}, 401, "This server requires an API key in the X-API-Key header."),
        ({"X-API-Key": "wrong"}, 401, "The API key is not valid."),
        ({"X-API-Key": ""}, 401, "This server requires an API key in the X-API-Key header."),
        ({"X-API-Key": KEY}, 200, None),
    ],
    ids=["missing", "wrong", "empty", "correct"],
)
def test_key_set(keyed, headers, status, message):
    response = keyed.get("/api/v1/findings", headers=headers)
    assert response.status_code == status
    if message:
        assert response.json()["error"] == {
            "code": "unauthorized",
            "message": message,
            "details": None,
        }


def test_key_set_guards_every_api_operation(keyed):
    paths = keyed.get("/openapi.json").json()["paths"]
    operations = [
        (method, re.sub(r"\{[^}]+\}", "1", path))
        for path, item in paths.items()
        if path.startswith("/api/v1/")
        for method in item
    ]
    assert len(operations) >= 15
    for method, url in operations:
        assert keyed.request(method, url).status_code == 401, (method, url)


def test_key_set_leaves_health_and_docs_open(keyed):
    for path in ("/healthz", "/readyz", "/openapi.json", "/docs"):
        assert keyed.get(path).status_code == 200, path
    meta = keyed.get("/api/v1/meta", headers={"X-API-Key": KEY}).json()
    assert meta["api_key_required"] is True


def test_key_unset_needs_no_header(client):
    assert client.get("/api/v1/findings").status_code == 200
    assert client.get("/api/v1/findings", headers={"X-API-Key": "anything"}).status_code == 200


def test_openapi_documents_the_header(client):
    schemes = client.get("/openapi.json").json()["components"]["securitySchemes"]
    assert schemes["APIKeyHeader"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "Required only when the server sets CCO_API_KEY.",
    }
