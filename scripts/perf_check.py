"""Check requirement N1 on this machine: ingest speed and findings-list latency.

N1: ingest a 100,000-row CUR CSV in under 30 seconds, and `GET /api/v1/findings` answers in
under 300 ms at the 95th percentile with 10,000 findings.

It builds the app on a new SQLite file and calls it in-process, so the times leave out the
network. Exits 1 if a target is missed.

Usage, from the repository root: uv run --project backend python scripts/perf_check.py
"""

import io
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

CUR_ROWS = 100_000
FINDINGS = 10_000
REQUESTS = 200
HEADER = (
    "line_item_usage_start_date,line_item_usage_end_date,line_item_usage_account_id,"
    "line_item_product_code,line_item_usage_type,line_item_resource_id,product_region_code,"
    "line_item_usage_amount,pricing_unit,line_item_unblended_cost,line_item_currency_code,"
    "line_item_line_item_type,resource_tags\n"
)


def volume_id(n: int) -> str:
    return f"vol-{n:017x}"


def cur_csv() -> bytes:
    """100,000 daily rows: 10,000 volumes over 10 days of November 2026."""
    out = io.StringIO()
    out.write(HEADER)
    for row in range(CUR_ROWS):
        day = row % 10 + 1
        out.write(
            f"2026-11-{day:02d}T00:00:00Z,2026-11-{day + 1:02d}T00:00:00Z,111111111111,AmazonEC2,"
            f"EUN1-EBS:VolumeUsage.gp3,{volume_id(row // 10)},eu-north-1,0.33,GB-Mo,0.0264,"
            "USD,Usage,\n"
        )
    return out.getvalue().encode()


def inventory_json() -> bytes:
    """10,000 unattached volumes, so the analysis opens 10,000 findings."""
    resources = [
        {
            "resource_id": volume_id(n),
            "resource_type": "ebs_volume",
            "region": "eu-north-1",
            "state": "available",
            "size_gb": 10,
            "volume_type": "gp3",
        }
        for n in range(FINDINGS)
    ]
    body = {"schema_version": "1.0", "provider": "aws", "account_id": "111111111111"}
    body["resources"] = resources
    return json.dumps(body).encode()


def upload(client: TestClient, name: str, content: bytes) -> tuple[float, dict]:
    start = time.perf_counter()
    response = client.post("/api/v1/ingestions", files={"file": (name, content)})
    elapsed = time.perf_counter() - start
    if response.status_code != 201:
        sys.exit(f"{name}: HTTP {response.status_code} {response.text[:300]}")
    return elapsed, response.json()


def p95_ms(client: TestClient, url: str) -> tuple[float, float]:
    times = []
    for _ in range(REQUESTS):
        start = time.perf_counter()
        response = client.get(url)
        times.append((time.perf_counter() - start) * 1000)
        if response.status_code != 200:
            sys.exit(f"{url}: HTTP {response.status_code}")
    return statistics.median(times), statistics.quantiles(times, n=20)[18]


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        database_url = f"sqlite:///{Path(tmp) / 'perf.db'}"
        settings = Settings(database_url=database_url, max_upload_mb=200, log_level="WARNING")
        with TestClient(create_app(settings)) as client:
            ingest_s, cur = upload(client, "cur-100k.csv", cur_csv())
            _, inv = upload(client, "inventory-10k.json", inventory_json())
            open_findings = client.get("/api/v1/summary").json()["open_findings"]
            urls = [
                "/api/v1/findings",
                "/api/v1/findings?sort=-monthly_cost&page_size=100",
                "/api/v1/findings?provider=aws&status=open&q=vol-&page=50",
            ]
            latencies = {url: p95_ms(client, url) for url in urls}

    print(
        f"CUR upload: {cur['rows_ingested']:,} of {cur['rows_total']:,} rows in {ingest_s:.1f} s "
        f"(target under 30 s), including the analysis run"
    )
    print(f"Inventory upload: {inv['rows_ingested']:,} resources; open findings: {open_findings:,}")
    print(f"GET findings, {REQUESTS} requests each (target p95 under 300 ms):")
    for url, (median, p95) in latencies.items():
        print(f"  median {median:6.1f} ms   p95 {p95:6.1f} ms   {url}")

    ok = (
        cur["rows_ingested"] == CUR_ROWS
        and ingest_s < 30
        and open_findings >= FINDINGS
        and all(p95 < 300 for _, p95 in latencies.values())
    )
    print("N1: PASS" if ok else "N1: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
