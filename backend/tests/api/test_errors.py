"""Error envelope (T4.1, R6.2): every failure has the same shape and the matching status."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.api.helpers import SAMPLES

SAMPLE = b"line_item_usage_type,line_item_unblended_cost\n"


def assert_envelope(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    return body["error"]


@pytest.mark.parametrize(
    ("method", "path", "kwargs", "status", "code"),
    [
        ("get", "/api/v1/no-such-path", {}, 404, "not_found"),
        ("get", "/api/v1/findings/9999", {}, 404, "not_found"),
        ("delete", "/healthz", {}, 405, "method_not_allowed"),
        ("post", "/api/v1/remediation-plans", {"json": {}}, 422, "validation_error"),
        ("get", "/api/v1/findings", {"params": {"page_size": 500}}, 422, "validation_error"),
        ("get", "/api/v1/findings", {"params": {"sort": "colour"}}, 422, "invalid_sort"),
    ],
)
def test_envelope_for_client_errors(client, method, path, kwargs, status, code):
    assert_envelope(getattr(client, method)(path, **kwargs), status, code)


def test_validation_details_name_the_field(client):
    error = assert_envelope(
        client.post("/api/v1/remediation-plans", json={"finding_ids": []}), 422, "validation_error"
    )
    assert error["details"][0]["loc"] == ["body", "finding_ids"]


def test_envelope_for_409(client):
    files = {"file": ("cur.csv", (SAMPLES / "aws_cur_legacy_2026-11.csv").read_bytes(), "text/csv")}
    assert client.post("/api/v1/ingestions", files=files).status_code == 201
    error = assert_envelope(client.post("/api/v1/ingestions", files=files), 409, "duplicate_file")
    assert "ingestion_id" in error["details"]


def test_envelope_for_413(db_url):
    with TestClient(create_app(Settings(database_url=db_url, max_upload_mb=1))) as client:
        files = {"file": ("big.csv", SAMPLE + b"0" * (1024 * 1024), "text/csv")}
        assert_envelope(client.post("/api/v1/ingestions", files=files), 413, "payload_too_large")


def test_envelope_for_500_hides_the_cause(db_url):
    app = create_app(Settings(database_url=db_url))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret detail from deep inside")

    with TestClient(app, raise_server_exceptions=False) as client:
        error = assert_envelope(client.get("/boom"), 500, "internal_error")
    assert "secret" not in error["message"]
    assert error["details"] is None


def test_405_keeps_the_allow_header(client):
    response = client.put("/api/v1/findings/1")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert "GET" in response.headers["allow"]


def test_openapi_documents_the_envelope_for_401_and_422():
    from app.main import create_app as make

    spec = make(Settings(database_url="sqlite://")).openapi()
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    for path, operations in spec["paths"].items():
        if not path.startswith("/api/v1"):
            continue
        for operation in operations.values():
            for code in ("401", "422"):
                schema = operation["responses"][code]["content"]["application/json"]["schema"]
                assert schema == {"$ref": "#/components/schemas/ErrorOut"}, (path, code)
