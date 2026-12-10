"""Shared constants and helpers for API tests."""

from datetime import UTC, datetime
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
NOW = datetime(2026, 12, 11, 9, tzinfo=UTC)
F = "/api/v1/findings"


def items(client, **params):
    response = client.get(F, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def finding_id(client, resource_id):
    return next(
        i["id"] for i in items(client, page_size=200)["items"] if i["resource_id"] == resource_id
    )
