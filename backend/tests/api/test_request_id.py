"""Request ID header and request log lines (T4.2, R6.6, N6)."""

import json
import re
import time

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

HEX_ID = re.compile(r"[0-9a-f]{32}")


@pytest.fixture
def app(db_url):
    app = create_app(Settings(database_url=db_url))

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("boom")

    @app.post("/slow-task", status_code=202)
    def slow_task(background: BackgroundTasks) -> None:
        background.add_task(time.sleep, 0.5)

    return app


def log_lines(capsys) -> list[dict]:
    return [
        json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")
    ]


def test_every_response_has_a_request_id(app):
    with TestClient(app) as client:
        responses = [client.get("/healthz"), client.get("/api/v1/nope"), client.get("/boom")]
    assert [r.status_code for r in responses] == [200, 404, 500]
    ids = [r.headers["X-Request-ID"] for r in responses]
    assert all(HEX_ID.fullmatch(i) for i in ids)
    assert len(set(ids)) == 3


@pytest.mark.parametrize(
    ("sent", "kept"),
    [("trace-42.a_b", True), ("x" * 65, False), ("has space", False), ("", False)],
)
def test_caller_id_is_kept_only_when_it_is_a_short_token(app, sent, kept):
    with TestClient(app) as client:
        got = client.get("/healthz", headers={"X-Request-ID": sent}).headers["X-Request-ID"]
    assert (got == sent) is kept
    if not kept:
        assert HEX_ID.fullmatch(got)


def test_request_log_line_has_id_method_path_status_and_duration(app, capsys):
    with TestClient(app) as client:
        response = client.get("/api/v1/findings", headers={"X-Request-ID": "req-1"})
    line = next(entry for entry in log_lines(capsys) if entry["logger"] == "cco.request")
    assert response.status_code == 200
    assert line["request_id"] == "req-1"
    assert (line["method"], line["path"], line["status"]) == ("GET", "/api/v1/findings", 200)
    assert isinstance(line["duration_ms"], float)


def test_unhandled_error_is_logged_with_the_request_id(app, capsys):
    with TestClient(app) as client:
        client.get("/boom", headers={"X-Request-ID": "req-500"})
    lines = log_lines(capsys)
    error = next(entry for entry in lines if entry["logger"] == "cco.errors")
    access = next(entry for entry in lines if entry["logger"] == "cco.request")
    assert error["request_id"] == access["request_id"] == "req-500"
    assert "RuntimeError: boom" in error["exc_info"]
    assert access["status"] == 500


def test_browser_can_read_the_header(db_url):
    settings = Settings(database_url=db_url, cors_origins=["http://localhost:5173"])
    with TestClient(create_app(settings)) as client:
        response = client.get("/healthz", headers={"Origin": "http://localhost:5173"})
    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()


def test_request_is_logged_when_the_response_is_sent_not_after_background_tasks(app, capsys):
    with TestClient(app) as client:
        assert client.post("/slow-task").status_code == 202
    line = next(e for e in log_lines(capsys) if e.get("path") == "/slow-task")
    assert line["status"] == 202
    assert line["duration_ms"] < 400
