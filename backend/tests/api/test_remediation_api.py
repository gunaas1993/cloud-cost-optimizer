"""GET /findings/{id}/remediation (T3.3)."""

from tests.api.helpers import F, finding_id
from tests.unit.test_templates import design_json


def test_remediation_matches_design_9_1(seeded):
    fid = finding_id(seeded, "vol-0a1b2c3d4e5f60718")
    response = seeded.get(f"{F}/{fid}/remediation")
    assert response.status_code == 200
    assert response.json() == {**design_json("### 9.1 Output shape"), "finding_id": fid}


def test_billing_only_elastic_ip_is_blocked(seeded):
    fid = finding_id(seeded, "52.4.200.17")
    body = seeded.get(f"{F}/{fid}/remediation").json()
    assert body["blocked"] is True
    assert body["steps"] == []
    assert body["blocked_reason"].startswith("resource_id is an IP address")


def test_remediation_of_unknown_finding_is_404(seeded):
    response = seeded.get(f"{F}/9999/remediation")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"

