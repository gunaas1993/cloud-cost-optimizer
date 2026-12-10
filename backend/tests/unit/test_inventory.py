import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.ingest.inventory import InvalidInventory, parse_inventory
from app.ingest.records import RowError

SAMPLES = Path(__file__).resolve().parents[3] / "samples"


def doc(**overrides):
    base = {
        "schema_version": "1.0",
        "provider": "aws",
        "account_id": "111111111111",
        "collected_at": "2026-12-01T00:00:00Z",
        "resources": [
            {
                "resource_id": "vol-0a1b2c3d4e5f60718",
                "resource_type": "ebs_volume",
                "region": "us-east-1",
                "state": "available",
                "size_gb": 100,
                "created_at": "2026-03-02T10:00:00Z",
                "attributes": {"volume_type": "gp3"},
                "tags": {"team": "ci"},
            }
        ],
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    ("filename", "provider", "count"),
    [("aws_inventory.json", "aws", 32), ("azure_inventory.json", "azure", 12)],
)
def test_sample_inventories_load(filename, provider, count):
    data = json.loads((SAMPLES / filename).read_text())
    result = parse_inventory(data)
    assert result.provider == provider
    assert result.errors == []
    assert len(result.records) == len(data["resources"]) == count


def test_record_fields_and_keys():
    result = parse_inventory(doc())
    record = result.records[0]
    assert record.resource_key == "vol-0a1b2c3d4e5f60718"
    assert record.account_id == "111111111111"
    assert record.size_gb == 100
    assert record.created_at == datetime(2026, 3, 2, 10, tzinfo=UTC)
    assert record.attributes == {"volume_type": "gp3"}
    assert record.metrics == {}
    assert result.collected_at == datetime(2026, 12, 1, tzinfo=UTC)


def test_azure_keys_are_lowercased():
    rid = "/subscriptions/S/resourceGroups/RG/providers/Microsoft.Compute/disks/Disk1"
    data = doc(
        provider="azure",
        account_id="S",
        resources=[{"resource_id": rid, "resource_type": "azure_disk", "state": "Unattached"}],
    )
    assert parse_inventory(data).records[0].resource_key == rid.lower()


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"schema_version": "2.0"}, 'schema_version must be "1.0"'),
        ({"provider": "gcp"}, "provider must be one of"),
        ({"account_id": ""}, "account_id is required"),
        ({"resources": "nope"}, "resources must be a list"),
    ],
)
def test_document_errors_are_clear(overrides, message):
    with pytest.raises(InvalidInventory) as error:
        parse_inventory(doc(**overrides))
    assert any(message in m for m in error.value.messages)


@pytest.mark.parametrize(
    ("resource", "reason"),
    [
        ({"resource_type": "ebs_volume"}, "resource_id is required"),
        ({"resource_id": "vol-1"}, "resource_type is required"),
        ({"resource_id": "vol-1", "resource_type": "azure_disk"}, "not a valid aws resource_type"),
        ({"resource_id": "vol-1", "resource_type": "ebs_volume", "size_gb": "big"}, "size_gb"),
        (
            {"resource_id": "vol-1", "resource_type": "ebs_volume", "created_at": "yesterday"},
            "created_at",
        ),
        ({"resource_id": "vol-1", "resource_type": "ebs_volume", "attributes": []}, "attributes"),
        ("not an object", "must be an object"),
    ],
)
def test_resource_errors_are_reported_per_row(resource, reason):
    result = parse_inventory(doc(resources=[resource]))
    assert result.records == []
    assert len(result.errors) == 1
    assert isinstance(result.errors[0], RowError)
    assert result.errors[0].row == 1
    assert reason in result.errors[0].reason


def test_rejected_rows_keep_their_resource_keys():
    data = doc(
        resources=[
            {"resource_id": "vol-1", "resource_type": "ebs_volume", "created_at": "bad"},
            {"resource_id": "vol-2", "resource_type": "ebs_volume", "size_gb": 1e30},
            {"resource_type": "ebs_volume"},
            "not an object",
        ]
    )
    result = parse_inventory(data)
    assert result.records == []
    assert len(result.errors) == 4
    assert result.rejected_keys == {"vol-1", "vol-2"}
    assert "size_gb must be a number from 0 to 1000000" in result.errors[1].reason
