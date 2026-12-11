# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.49"]
# ///
"""Drive the deployed dashboard through the live demo (design 14) and capture evidence.

Each step runs on its own, because the remediation script runs between them in a terminal:

  scan      start an AWS scan from Data Sources, wait for it, check the 4 expected findings,
            and save live-1-*.png
  download  select the 3 demo findings and download remediation-plan.sh with the
            "Download script" button
  rescan    scan again, check that the 3 demo findings are resolved and realized savings are
            above 0, and save live-3-*.png

Usage, from the repository root:
  uv run scripts/demo/live_demo.py scan     --url http://<public_ip>
  uv run scripts/demo/live_demo.py download --url http://<public_ip> --save remediation-plan.sh
  uv run scripts/demo/live_demo.py rescan   --url http://<public_ip>
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "docs" / "screenshots"
DEMO_RULES = {"AWS-EBS-UNATTACHED", "AWS-EIP-IDLE", "AWS-SNAPSHOT-ORPHANED"}
SCAN_TIMEOUT_MS = 180_000


def api(base_url: str, path: str) -> dict:
    """GET a JSON document from the deployed API."""
    with urllib.request.urlopen(f"{base_url}/api/v1{path}", timeout=30) as response:  # noqa: S310
        return json.load(response)


def demo_findings(base_url: str, status: str) -> list[dict]:
    """Findings for the three demo resources (Name tag starts with cco-demo-) in one status."""
    items = api(base_url, f"/findings?status={status}&page_size=100")["items"]
    return [f for f in items if (f.get("resource_name") or "").startswith("cco-demo-")]


def shot(page: Page, name: str, full_page: bool = True) -> None:
    page.wait_for_timeout(1200)  # let chart animations finish
    page.screenshot(path=SHOTS / f"{name}.png", full_page=full_page)
    print(f"  saved docs/screenshots/{name}.png")


def run_scan(page: Page, base_url: str) -> None:
    """Start a scan from Data Sources and wait until it succeeds."""
    page.goto(f"{base_url}/data-sources")
    page.get_by_role("button", name="Start scan").click()
    expect(page.get_by_text("Found ", exact=False)).to_be_visible(timeout=SCAN_TIMEOUT_MS)
    page.wait_for_timeout(5000)  # the scan starts an analysis; give it time to finish
    print("  scan succeeded")


def step_scan(page: Page, base_url: str) -> None:
    run_scan(page, base_url)
    shot(page, "live-1-scan", full_page=False)
    open_findings = api(base_url, "/findings?status=open&page_size=100")["items"]
    rules = sorted(f["rule_id"] for f in open_findings)
    print(f"  open findings: {rules}")
    if not set(rules) >= DEMO_RULES | {"AWS-EC2-IDLE"}:
        sys.exit(f"Expected the 3 demo findings and AWS-EC2-IDLE, got {rules}")
    page.goto(f"{base_url}/findings")
    expect(page.locator("tbody tr").first).to_be_visible()
    shot(page, "live-1-findings")
    page.goto(base_url)
    expect(page.get_by_text("Monthly waste", exact=True)).to_be_visible()
    shot(page, "live-1-overview")


def step_download(page: Page, base_url: str, save: Path) -> None:
    targets = demo_findings(base_url, "open")
    if {f["rule_id"] for f in targets} != DEMO_RULES:
        sys.exit(f"Expected one open finding per demo rule, got {[f['rule_id'] for f in targets]}")
    page.goto(f"{base_url}/findings")
    for finding in targets:
        label = finding.get("resource_name") or finding["resource_id"]
        page.get_by_role("checkbox", name=f"Select {label}", exact=True).check()
    shot(page, "live-2-selected")
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Download script").click()
    download_info.value.save_as(save)
    print(f"  saved {save} for findings {sorted(f['id'] for f in targets)}")


def step_rescan(page: Page, base_url: str) -> None:
    run_scan(page, base_url)
    resolved = demo_findings(base_url, "resolved")
    summary = api(base_url, "/summary")
    print(f"  resolved demo findings: {sorted(f['rule_id'] for f in resolved)}")
    print(f"  realized monthly savings: {summary['realized_monthly_savings']}")
    if {f["rule_id"] for f in resolved} != DEMO_RULES:
        sys.exit("Expected all 3 demo findings to be resolved.")
    if float(summary["realized_monthly_savings"]) <= 0:
        sys.exit("Expected realized savings above 0.")
    page.goto(f"{base_url}/findings?status=open&status=resolved")
    expect(page.locator("tbody tr").first).to_be_visible()
    shot(page, "live-3-findings")
    page.goto(base_url)
    expect(page.get_by_text("Monthly waste", exact=True)).to_be_visible()
    shot(page, "live-3-overview")
    page.goto(f"{base_url}/history")
    shot(page, "live-3-history")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["scan", "download", "rescan"])
    parser.add_argument("--url", required=True, help="the deployed app, such as http://<public_ip>")
    parser.add_argument("--save", type=Path, default=Path("remediation-plan.sh"))
    args = parser.parse_args()
    base_url = args.url.rstrip("/")
    SHOTS.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        print(f"Step {args.step}")
        if args.step == "scan":
            step_scan(page, base_url)
        elif args.step == "download":
            step_download(page, base_url, args.save)
        else:
            step_rescan(page, base_url)
        browser.close()
    if errors:
        sys.exit("The page raised errors:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
