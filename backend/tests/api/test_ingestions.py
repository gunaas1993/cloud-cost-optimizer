import gzip
import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.config import Settings
from app.main import create_app
from app.models import AnalysisRun, CostLineItem, Ingestion, Resource
from app.services.analysis import _LOCK
from app.services.ingestion import IngestionService

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
URL = "/api/v1/ingestions"

HEADER = (
    "line_item_usage_start_date,line_item_usage_end_date,line_item_usage_account_id,"
    "line_item_product_code,line_item_usage_type,line_item_resource_id,product_region_code,"
    "line_item_usage_amount,pricing_unit,line_item_unblended_cost,line_item_currency_code,"
    "line_item_line_item_type,resource_tags\n"
)


def cur_row(day: int, cost: str = "1.00", account: str = "111111111111", currency: str = "USD"):
    return (
        f"2026-11-{day:02d}T00:00:00Z,2026-11-{day + 1:02d}T00:00:00Z,{account},AmazonEC2,"
        f"USE1-EBS:VolumeUsage.gp3,vol-1,us-east-1,1,GB-Mo,{cost},{currency},Usage,\n"
    )


def upload(client, name: str, content: bytes, **form):
    data = {k: str(v).lower() if isinstance(v, bool) else v for k, v in form.items()}
    return client.post(URL, files={"file": (name, content)}, data=data)


def count(session, model, *where):
    return session.scalar(select(func.count()).select_from(model).where(*where))


def test_upload_sample_cur2_returns_201(client, session):
    content = (SAMPLES / "aws_cur2_2026-11.csv.gz").read_bytes()
    response = upload(client, "aws_cur2_2026-11.csv.gz", content)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_type"] == "aws_cur2"
    assert body["provider"] == "aws"
    assert body["status"] == "completed"
    assert body["rows_rejected"] == 0
    assert body["rows_ingested"] == body["rows_total"] > 0
    assert body["period_start"] == "2026-11-01T00:00:00Z"
    assert body["period_end"] == "2026-12-01T00:00:00Z"
    assert body["analysis_run_id"] is not None
    assert count(session, CostLineItem) == body["rows_ingested"]
    run = session.get(AnalysisRun, body["analysis_run_id"])
    assert run.trigger == "ingestion"
    assert run.ingestion_id == body["id"]


@pytest.mark.parametrize(
    ("filename", "source_type"),
    [
        ("aws_cur_legacy_2026-11.csv", "aws_cur_legacy"),
        ("aws_focus_2026-11.csv", "focus"),
        ("azure_cost_export_2026-11.csv", "azure_export"),
        ("azure_focus_2026-11.json", "focus"),
        ("aws_inventory.json", "inventory"),
        ("azure_inventory.json", "inventory"),
    ],
)
def test_every_sample_uploads(client, filename, source_type):
    response = upload(client, filename, (SAMPLES / filename).read_bytes())
    assert response.status_code == 201, response.text
    assert response.json()["source_type"] == source_type
    assert response.json()["rows_rejected"] == 0


def test_duplicate_returns_409_with_existing_id(client):
    content = (HEADER + cur_row(1)).encode()
    first = upload(client, "a.csv", content).json()
    response = upload(client, "a-again.csv", content)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "duplicate_file"
    assert error["details"] == {"ingestion_id": first["id"]}


def test_forced_reupload_replaces_without_doubling(client, session):
    content = (HEADER + cur_row(1) + cur_row(2)).encode()
    first = upload(client, "a.csv", content).json()
    second = upload(client, "a.csv", content, force=True)
    assert second.status_code == 201
    assert first["status"] == second.json()["status"] == "completed"
    assert count(session, Ingestion) == 1
    assert count(session, CostLineItem) == 2


def test_failed_forced_reupload_keeps_the_earlier_one(client, session):
    content = (HEADER + cur_row(1)).encode()
    first = upload(client, "a.csv", content).json()
    # The same bytes read as FOCUS give no valid row, so the forced replacement fails.
    again = upload(client, "a.csv", content, force=True, source_type="focus")
    assert again.status_code == 422
    assert again.json()["error"]["code"] == "no_valid_rows"
    assert again.json()["error"]["details"]["ingestion_id"] is None
    session.expire_all()
    assert session.get(Ingestion, first["id"]).status == "completed"
    assert count(session, Ingestion) == 1
    assert count(session, CostLineItem) == 1


def test_no_valid_rows_stores_a_failed_ingestion(client, session):
    response = upload(client, "eur.csv", (HEADER + cur_row(1, currency="EUR")).encode())
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "no_valid_rows"
    assert error["details"]["errors_sample"] == [{"row": 2, "reason": "unsupported currency: EUR"}]
    assert count(session, Ingestion, Ingestion.status == "failed") == 1


def test_bad_rows_are_counted(client):
    content = (HEADER + cur_row(1) + cur_row(2, cost="abc") + cur_row(3)).encode()
    body = upload(client, "mixed.csv", content).json()
    assert body["status"] == "completed_with_errors"
    assert body["rows_total"] == 3
    assert body["rows_ingested"] == 2
    assert body["rows_rejected"] == 1
    assert body["errors_sample"][0]["row"] == 3


def test_overlapping_export_replaces_earlier_rows(client, session):
    upload(client, "nov-a.csv", (HEADER + cur_row(1, "1.00") + cur_row(2, "1.00")).encode())
    upload(client, "nov-b.csv", (HEADER + cur_row(2, "5.00") + cur_row(3, "5.00")).encode())
    costs = session.scalars(select(CostLineItem.cost).order_by(CostLineItem.usage_start)).all()
    assert [str(c) for c in costs] == ["1.000000", "5.000000", "5.000000"]
    # A different account is not touched.
    upload(client, "other.csv", (HEADER + cur_row(2, "9.00", account="222222222222")).encode())
    assert count(session, CostLineItem) == 4


def test_upload_over_the_limit_returns_413(db_url):
    app = create_app(Settings(database_url=db_url, max_upload_mb=1))
    with TestClient(app) as small:
        response = upload(small, "big.csv", b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_unknown_format_returns_422_with_headers(client):
    response = upload(client, "x.csv", b"foo,bar\n1,2\n")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "unknown_format"
    assert error["details"] == {"headers_found": ["foo", "bar"]}


def test_invalid_source_type_and_file_return_422(client):
    assert upload(client, "a.csv", b"a,b\n", source_type="zip").json()["error"]["code"] == (
        "invalid_source_type"
    )
    assert upload(client, "a.json", b"[1, 2").json()["error"]["code"] == "invalid_file"
    inventory_as_billing = upload(
        client, "a.csv", (HEADER + cur_row(1)).encode(), source_type="inventory"
    )
    assert inventory_as_billing.json()["error"]["code"] == "invalid_inventory"
    missing_file = client.post(URL)
    assert missing_file.status_code == 422
    assert missing_file.json()["error"]["code"] == "validation_error"


def test_explicit_source_type(client):
    response = upload(client, "a.csv", (HEADER + cur_row(1)).encode(), source_type="aws_cur2")
    assert response.status_code == 201
    assert response.json()["source_type"] == "aws_cur2"


def test_list_paging_and_get(client):
    ids = [
        upload(client, f"{d}.csv", (HEADER + cur_row(d)).encode()).json()["id"] for d in (1, 2, 3)
    ]
    page = client.get(URL, params={"page": 1, "page_size": 2}).json()
    assert page["total"] == 3
    assert page["page_size"] == 2
    assert [i["id"] for i in page["items"]] == [ids[2], ids[1]]
    assert [
        i["id"] for i in client.get(URL, params={"page": 2, "page_size": 2}).json()["items"]
    ] == [ids[0]]
    assert client.get(URL, params={"page_size": 201}).status_code == 422
    assert client.get(URL, params={"page": 0}).status_code == 422
    assert client.get(f"{URL}/{ids[0]}").json()["id"] == ids[0]
    missing = client.get(f"{URL}/999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_delete_removes_rows_and_reruns_analysis(client, session):
    body = upload(client, "a.csv", (HEADER + cur_row(1)).encode()).json()
    runs_before = count(session, AnalysisRun)
    assert client.delete(f"{URL}/{body['id']}").status_code == 204
    assert count(session, Ingestion) == 0
    assert count(session, CostLineItem) == 0
    assert count(session, AnalysisRun) == runs_before + 1
    assert client.delete(f"{URL}/{body['id']}").status_code == 404


def inventory(resources, account="111111111111"):
    return json.dumps(
        {"schema_version": "1.0", "provider": "aws", "account_id": account, "resources": resources}
    ).encode()


def vol(rid, state="available"):
    return {"resource_id": rid, "resource_type": "ebs_volume", "state": state, "size_gb": 10}


def test_inventory_upload_is_a_full_snapshot(client, session):
    upload(client, "inv1.json", inventory([vol("vol-1"), vol("vol-2")]))
    upload(client, "inv2.json", inventory([vol("vol-2", "in-use"), vol("vol-3")]))
    rows = {r.resource_key: r for r in session.scalars(select(Resource))}
    assert rows["vol-1"].gone is True
    assert rows["vol-2"].gone is False
    assert rows["vol-2"].state == "in-use"
    assert rows["vol-3"].gone is False
    assert rows["vol-3"].source == "upload"
    # Another account is a separate snapshot.
    upload(client, "inv3.json", inventory([vol("vol-9")], account="222222222222"))
    session.expire_all()
    assert session.scalar(select(Resource).where(Resource.resource_key == "vol-3")).gone is False


def test_inventory_errors(client):
    bad_doc = upload(
        client, "inv.json", json.dumps({"schema_version": "9", "resources": []}).encode()
    )
    assert bad_doc.status_code == 422
    assert bad_doc.json()["error"]["code"] == "invalid_inventory"
    all_bad = upload(client, "inv2.json", inventory([{"resource_type": "ebs_volume"}]))
    assert all_bad.status_code == 422
    assert (
        all_bad.json()["error"]["details"]["errors_sample"][0]["reason"]
        == "resource_id is required"
    )
    partial = upload(client, "inv3.json", inventory([vol("vol-1"), {"resource_id": "x"}]))
    assert partial.status_code == 201
    assert partial.json()["rows_rejected"] == 1


def test_deleting_an_inventory_removes_its_resources(client, session):
    body = upload(client, "inv.json", inventory([vol("vol-1")])).json()
    client.delete(f"{URL}/{body['id']}")
    assert count(session, Resource) == 0


def test_a_file_without_data_rows_is_rejected(client, session):
    response = upload(client, "header-only.csv", HEADER.encode())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "no_valid_rows"
    assert session.scalar(select(Ingestion)).status == "failed"


def test_an_empty_inventory_marks_nothing_gone(client, session):
    upload(client, "inv1.json", inventory([vol("vol-1")]))
    empty = upload(client, "inv2.json", inventory([]))
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "no_valid_rows"
    assert session.scalar(select(Resource)).gone is False


def test_a_rejected_inventory_row_does_not_mark_its_resource_gone(client, session):
    upload(client, "inv1.json", inventory([vol("vol-1"), vol("vol-2")]))
    typo = {**vol("vol-2"), "created_at": "bad"}
    partial = upload(client, "inv2.json", inventory([vol("vol-1"), typo]))
    assert partial.json()["rows_rejected"] == 1
    session.expire_all()
    assert session.scalar(select(Resource).where(Resource.resource_key == "vol-2")).gone is False


def test_inventory_sent_with_a_billing_source_type(client):
    response = upload(client, "inv.json", inventory([vol("vol-1")]), source_type="aws_cur2")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "source_type_mismatch"


def test_corrupt_gzip_returns_422(client):
    packed = bytearray(gzip.compress((HEADER + cur_row(1) * 2000).encode()))
    packed[len(packed) // 2 : len(packed) // 2 + 16] = b"\x00" * 16
    response = upload(client, "cur.csv.gz", bytes(packed))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_file"


def test_gzip_that_unpacks_past_the_limit_returns_413(db_url):
    app = create_app(Settings(database_url=db_url, max_uncompressed_mb=1))
    content = gzip.compress((HEADER + cur_row(1) * 20_000).encode())
    with TestClient(app) as small:
        response = upload(small, "bomb.csv.gz", content)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_oversized_upload_is_rejected_before_it_is_read(db_url, monkeypatch):
    def never(*_args):
        raise AssertionError("the body should not reach the service")

    monkeypatch.setattr(IngestionService, "_save", never)
    app = create_app(Settings(database_url=db_url, max_upload_mb=1))
    with TestClient(app) as small:
        response = upload(small, "big.csv", b"x" * (3 * 1024 * 1024))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_upload_waits_for_a_running_analysis(client):
    hold = threading.Thread(target=lambda: (time.sleep(0.3), _LOCK.release()))
    _LOCK.acquire()
    hold.start()
    response = upload(client, "cur.csv", (HEADER + cur_row(1)).encode())
    hold.join()
    assert response.status_code == 201
    assert response.json()["analysis_run_id"] is not None
