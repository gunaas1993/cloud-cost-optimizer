import csv
import gzip
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.ingest.detect import UnknownFormat, detect
from app.ingest.parsers import (
    InvalidFile,
    RowError,
    map_charge_type,
    open_upload,
    parse_date,
    parse_rows,
)
from app.ingest.records import CostLineItem

SAMPLES = Path(__file__).resolve().parents[3] / "samples"
VOL = "vol-0a1b2c3d4e5f60718"


def parse_file(path: Path, source_type: str | None = None):
    with open_upload(path) as upload:
        kind = source_type or detect(upload.headers)
        results = list(parse_rows(kind, upload.rows))
    good = [r for r in results if isinstance(r, CostLineItem)]
    bad = [r for r in results if isinstance(r, RowError)]
    return kind, good, bad


def data_row_count(path: Path) -> int:
    if path.suffix == ".json":
        return len(json.loads(path.read_text())["items"])
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="") as handle:
        return sum(1 for _ in csv.reader(handle)) - 1


@pytest.mark.parametrize(
    ("filename", "source_type", "provider"),
    [
        ("aws_cur2_2026-11.csv.gz", "aws_cur2", "aws"),
        ("aws_cur_legacy_2026-11.csv", "aws_cur_legacy", "aws"),
        ("aws_focus_2026-11.csv", "focus", "aws"),
        ("azure_cost_export_2026-11.csv", "azure_export", "azure"),
        ("azure_focus_2026-11.json", "focus", "azure"),
    ],
)
def test_each_sample_parses_completely(filename, source_type, provider):
    path = SAMPLES / filename
    kind, good, bad = parse_file(path)
    assert kind == source_type
    assert bad == []
    assert len(good) == data_row_count(path)
    assert {item.provider for item in good} == {provider}
    assert all(item.currency == "USD" for item in good)


def test_all_aws_formats_agree_on_usage_cost():
    totals = []
    for name in ("aws_cur2_2026-11.csv.gz", "aws_cur_legacy_2026-11.csv", "aws_focus_2026-11.csv"):
        _, good, _ = parse_file(SAMPLES / name)
        totals.append(sum(i.cost for i in good if i.charge_type == "usage"))
    assert totals[0] == totals[1] == totals[2]


@pytest.mark.parametrize(
    "filename", ["aws_cur2_2026-11.csv.gz", "aws_cur_legacy_2026-11.csv", "aws_focus_2026-11.csv"]
)
def test_worked_example_row_matches_design_6_4(filename):
    _, good, _ = parse_file(SAMPLES / filename)
    row = next(
        i
        for i in good
        if i.resource_key == VOL and i.usage_start == datetime(2026, 11, 14, tzinfo=UTC)
    )
    assert row.account_id == "111111111111"
    assert row.usage_end == datetime(2026, 11, 15, tzinfo=UTC)
    assert row.usage_type == "USE1-EBS:VolumeUsage.gp3"
    assert row.region == "us-east-1"
    assert row.quantity == Decimal("3.333333")
    assert row.unit == "GB-Mo"
    assert row.cost == Decimal("0.266667")
    assert row.charge_type == "usage"
    assert row.tags == {"team": "ci"}


def test_cur2_service_and_snapshot_arn_key():
    _, good, _ = parse_file(SAMPLES / "aws_cur2_2026-11.csv.gz")
    vol_row = next(i for i in good if i.resource_key == VOL)
    assert vol_row.service == "AmazonEC2"
    snap = next(i for i in good if "SnapshotUsage" in i.usage_type)
    assert snap.resource_id.startswith("arn:aws:ec2:")
    assert snap.resource_key.startswith("snap-")
    kinds = {i.charge_type for i in good}
    assert kinds == {"usage", "tax", "credit"}


def test_azure_export_dates_tags_and_keys():
    _, good, _ = parse_file(SAMPLES / "azure_cost_export_2026-11.csv")
    row = good[0]
    assert row.usage_end - row.usage_start == datetime(2026, 1, 2) - datetime(2026, 1, 1)
    assert row.resource_key == row.resource_id.lower()
    assert "/" in row.usage_type
    tagged = next(i for i in good if i.tags)
    assert all(isinstance(v, str) for v in tagged.tags.values())


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


CUR2_HEADER = (
    "line_item_usage_start_date,line_item_usage_end_date,line_item_usage_account_id,"
    "line_item_product_code,line_item_usage_type,line_item_resource_id,product_region_code,"
    "line_item_usage_amount,pricing_unit,line_item_unblended_cost,line_item_currency_code,"
    "line_item_line_item_type,resource_tags\n"
)
GOOD = "2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,0.5,USD,Usage,\n"


def test_bad_rows_are_counted_with_reasons(tmp_path):
    body = (
        CUR2_HEADER
        + GOOD
        + "not-a-date,2026-11-15T00:00:00Z,111111111111,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,0.5,USD,Usage,\n"
        + "2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,0.5,EUR,Usage,\n"
        + "2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,abc,USD,Usage,\n"
        + "2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,0.5,USD,Usage,\n"
        + "2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,U,vol-1,us-east-1,1,GB-Mo,0.5,USD,Usage,{bad json\n"
    )
    _, good, bad = parse_file(write(tmp_path, "bad.csv", body))
    assert len(good) == 1
    assert [e.row for e in bad] == [3, 4, 5, 6, 7]
    reasons = [e.reason for e in bad]
    assert "usage_start" in reasons[0]
    assert reasons[1] == "unsupported currency: EUR"
    assert "cost" in reasons[2]
    assert "account_id" in reasons[3]
    assert "tags" in reasons[4]


def test_unknown_header_lists_the_headers(tmp_path):
    path = write(tmp_path, "x.csv", "foo,bar\n1,2\n")
    with open_upload(path) as upload, pytest.raises(UnknownFormat) as error:
        detect(upload.headers)
    assert error.value.headers == ["foo", "bar"]


def test_explicit_source_type_skips_detection(tmp_path):
    path = write(tmp_path, "cur.csv", CUR2_HEADER + GOOD)
    kind, good, _ = parse_file(path, source_type="aws_cur2")
    assert kind == "aws_cur2"
    assert len(good) == 1


def test_detection_is_case_insensitive_and_ordered():
    assert detect(["LINE_ITEM_USAGE_TYPE"]) == "aws_cur2"
    assert detect(["lineItem/UsageType"]) == "aws_cur_legacy"
    assert detect(["BilledCost", "ChargePeriodStart"]) == "focus"
    assert detect(["MeterCategory", "PreTaxCost"]) == "azure_export"
    with pytest.raises(UnknownFormat):
        detect(["MeterCategory"])


def test_json_billing_list_and_items_forms(tmp_path):
    row = {
        "ProviderName": "AWS",
        "ChargePeriodStart": "2026-11-01",
        "ChargePeriodEnd": "2026-11-02",
        "SubAccountId": "111111111111",
        "ServiceName": "AmazonEC2",
        "x_UsageType": "U",
        "ResourceId": "vol-1",
        "RegionId": "us-east-1",
        "ConsumedQuantity": 1,
        "ConsumedUnit": "GB-Mo",
        "BilledCost": 0.25,
        "BillingCurrency": "USD",
        "ChargeCategory": "Usage",
        "Tags": {"team": "ci"},
    }
    for name, payload in [("list.json", [row]), ("items.json", {"items": [row]})]:
        _, good, bad = parse_file(write(tmp_path, name, json.dumps(payload)))
        assert bad == []
        assert good[0].cost == Decimal("0.25")
        assert good[0].tags == {"team": "ci"}
        assert good[0].usage_type == "U"


def test_focus_unknown_provider_is_rejected(tmp_path):
    row = {
        "ProviderName": "Oracle",
        "ChargePeriodStart": "2026-11-01",
        "ChargePeriodEnd": "2026-11-02",
        "SubAccountId": "1",
        "BilledCost": "1",
        "BillingCurrency": "USD",
        "ChargeCategory": "Usage",
    }
    _, good, bad = parse_file(write(tmp_path, "f.json", json.dumps([row])))
    assert good == []
    assert "provider" in bad[0].reason


def test_gzip_is_detected_from_content_not_name(tmp_path):
    path = tmp_path / "upload.bin"
    path.write_bytes(gzip.compress((CUR2_HEADER + GOOD).encode()))
    _, good, _ = parse_file(path)
    assert len(good) == 1


def test_inventory_json_is_recognised(tmp_path):
    path = write(tmp_path, "inv.json", json.dumps({"schema_version": "1.0", "resources": []}))
    with open_upload(path) as upload:
        assert upload.inventory == {"schema_version": "1.0", "resources": []}


@pytest.mark.parametrize("text", ["\x00\x01\x02 not text", "[1, 2", '{"a": 1}'])
def test_unreadable_files_raise(tmp_path, text):
    path = tmp_path / "x.json"
    path.write_bytes(text.encode() if text[0] != "\x00" else b"\xff\xfe\x00bad")
    with pytest.raises((InvalidFile, UnknownFormat)), open_upload(path) as upload:
        detect(upload.headers)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-14T00:00:00Z", datetime(2026, 11, 14, tzinfo=UTC)),
        ("2026-11-14T01:00:00+01:00", datetime(2026, 11, 14, tzinfo=UTC)),
        ("2026-11-14T00:00:00", datetime(2026, 11, 14, tzinfo=UTC)),
        ("2026-11-14", datetime(2026, 11, 14, tzinfo=UTC)),
        ("11/14/2026", datetime(2026, 11, 14, tzinfo=UTC)),
    ],
)
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Usage", "usage"),
        ("DiscountedUsage", "usage"),
        ("SavingsPlanCoveredUsage", "usage"),
        ("Credit", "credit"),
        ("Refund", "refund"),
        ("Tax", "tax"),
        ("Fee", "other"),
        ("Purchase", "other"),
        ("", "other"),
    ],
)
def test_charge_type_mapping(raw, expected):
    assert map_charge_type(raw) == expected


def test_csv_with_bom_and_crlf(tmp_path):
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbf" + (CUR2_HEADER + GOOD).replace("\n", "\r\n").encode())
    _, good, _ = parse_file(path)
    assert len(good) == 1
