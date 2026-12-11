# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.49"]
# ///
"""Capture each dashboard page into docs/screenshots/, checking the main journeys on the way (T5.7).

It starts the API itself on a free port, with a new SQLite database, demo mode on, and the
built dashboard (run `npm run build` in frontend/ first). Then it drives Chromium through:
load demo data, open a finding, download a script, acknowledge a finding, and upload a file.
Any failed check stops the script with a non-zero exit code.

Usage, from the repository root:
  uv run --with playwright playwright install chromium   # once
  uv run scripts/screenshots.py [--out docs/screenshots] [--headed]
"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
UPLOAD_SAMPLE = ROOT / "samples" / "aws_focus_2026-11.csv"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def running_api(port: int):
    """Run uvicorn with a throwaway database until the block ends."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "CCO_DATABASE_URL": f"sqlite:///{tmp}/cco.db",
            "CCO_DEMO_MODE": "true",
            "CCO_STATIC_DIR": str(DIST),
            "CCO_LOG_LEVEL": "WARNING",
        }
        command = ["uv", "run", "uvicorn", "app.main:app", "--port", str(port)]
        server = subprocess.Popen(command, cwd=ROOT / "backend", env=env)  # noqa: S603 - fixed argv
        try:
            wait_for(f"http://127.0.0.1:{port}/healthz")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.terminate()
            server.wait(timeout=10)


def wait_for(url: str, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):  # noqa: S310 - local URL we built
                return
        except OSError:
            time.sleep(0.3)
    sys.exit(f"The API did not answer at {url} within {timeout} seconds.")


def check_journeys(page: Page, base_url: str, out: Path) -> None:
    def shot(name: str, full_page: bool = True) -> None:
        page.screenshot(path=out / f"{name}.png", full_page=full_page)
        print(f"  saved {name}.png")

    print("Overview: empty state, then load demo data")
    page.goto(base_url)
    expect(page.get_by_text("No data yet")).to_be_visible()
    page.get_by_role("button", name="Load demo data").click()
    expect(page.get_by_text("Monthly waste", exact=True)).to_be_visible(timeout=20_000)
    expect(page.get_by_text("Last analysis:")).to_be_visible()
    page.wait_for_timeout(1500)  # let the chart animations finish
    shot("overview")

    print("Findings: table, drawer, remediation, acknowledge")
    page.get_by_role("link", name="Findings").click()
    rows = page.locator("tbody tr")
    expect(rows.first).to_be_visible()
    shot("findings")
    page.get_by_role("link").filter(has=page.locator('[title="vol-0a1b2c3d4e5f60718"]')).click()
    drawer = page.get_by_role("dialog")
    expect(drawer.get_by_text("aws ec2 delete-volume", exact=False).first).to_be_visible()
    shot("finding-drawer", full_page=False)  # the drawer is fixed to the viewport
    drawer.get_by_role("button", name="Acknowledge").click()
    expect(drawer.get_by_text("acknowledged", exact=True).first).to_be_visible()
    page.keyboard.press("Escape")

    print("Findings: download a script for two findings")
    page.get_by_role("checkbox", name="Select all rows").check()
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Download script").click()
    script = Path(download_info.value.path()).read_text()
    if not script.startswith("#!/usr/bin/env bash"):
        sys.exit("The downloaded script does not start with a bash shebang.")
    subprocess.run(["bash", "-n", download_info.value.path()], check=True)  # noqa: S603, S607

    print("Data Sources: upload a FOCUS export")
    page.get_by_role("link", name="Data Sources").click()
    page.get_by_label("Billing or inventory file").set_input_files(UPLOAD_SAMPLE)
    expect(page.get_by_text("rows ingested")).to_be_visible()
    shot("data-sources")

    print("Rules and History")
    page.get_by_role("link", name="Rules").click()
    expect(page.get_by_text("AWS-EBS-UNATTACHED")).to_be_visible()
    shot("rules")
    page.get_by_role("link", name="History").click()
    expect(page.get_by_role("cell", name="Demo").first).to_be_visible()
    page.wait_for_timeout(1500)
    shot("history")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    args = parser.parse_args()
    args.out = args.out.resolve()  # a relative --out must still print relative to the repo
    if not (DIST / "index.html").is_file():
        sys.exit("Build the dashboard first: cd frontend && npm run build")
    args.out.mkdir(parents=True, exist_ok=True)

    with running_api(free_port()) as base_url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        check_journeys(page, base_url, args.out)
        browser.close()
    if errors:
        sys.exit("The browser logged errors:\n" + "\n".join(errors))
    print(f"All journeys passed. Screenshots are in {args.out.relative_to(ROOT)}.")


if __name__ == "__main__":
    main()
