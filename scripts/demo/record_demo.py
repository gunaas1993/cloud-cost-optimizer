# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright>=1.49", "imageio-ffmpeg>=0.5"]
# ///
"""Record the product demo video against a running CCO, with captions and a visible cursor.

It drives the dashboard through every feature: upload billing exports and inventories,
explore the findings, open one with its evidence and fix, triage, download a remediation
script, upload the inventory taken after the fix to book realized savings, then History,
Rules, a live AWS scan, and the API docs. Chrome's screencast captures each frame, and
ffmpeg (from imageio-ffmpeg) encodes them to H.264.

--reset deletes every upload first, off camera, so the video starts with no data, and the
script puts the demo data back at the end (the 19 documented findings, all open). Without
--reset the target must start with no uploads.

Usage, from the repository root:
  uv run --with playwright playwright install chromium   # once
  uv run scripts/demo/record_demo.py --url http://localhost:8000 --reset
Writes docs/deck/media/cco-demo.mp4, its poster, and stills in docs/deck/img/demo-*.png.
"""

import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import Locator, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples"
PUBLIC_URL = "http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com"
DEMO_FILES = {
    "aws_cur2_2026-11.csv.gz",
    "azure_cost_export_2026-11.csv",
    "aws_inventory.json",
    "azure_inventory.json",
}
VIEWPORT = {"width": 1440, "height": 810}
SCALE = 4 / 3  # 1440 x 810 CSS pixels render as 1920 x 1080 frames

OVERLAY_JS = (Path(__file__).parent / "overlay.js").read_text()


def money(value: str) -> str:
    """An API money string as the dashboard shows it, with thousands separators."""
    return f"{Decimal(value):,.2f}"


class Api:
    """The few API calls the script makes off camera."""

    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") + "/api/v1"

    def call(self, method: str, path: str, body: dict | None = None) -> dict | None:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(  # noqa: S310 - the URL the operator passed
            self.base + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            text = response.read()
        return json.loads(text) if text else None

    def items(self, path: str) -> list[dict]:
        return self.call("GET", f"{path}?page_size=100")["items"]

    def summary(self) -> dict:
        return self.call("GET", "/summary")


class Screencast:
    """Collects Chrome screencast frames with their timestamps, then encodes them."""

    def __init__(self, page: Page, folder: Path):
        self.folder = folder
        self.frames: list[tuple[Path, float]] = []
        self.paused = False
        self.ended_at = 0.0
        self.session = page.context.new_cdp_session(page)
        self.session.on("Page.screencastFrame", self._on_frame)

    def _on_frame(self, params: dict) -> None:
        self.session.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        if self.paused:
            return  # the previous frame stays on screen meanwhile
        path = self.folder / f"f{len(self.frames):06d}.jpg"
        path.write_bytes(base64.b64decode(params["data"]))
        self.frames.append((path, params["metadata"]["timestamp"]))

    def start(self) -> None:
        self.session.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 90, "maxWidth": 1920, "maxHeight": 1080},
        )

    def stop(self) -> None:
        self.ended_at = time.time()
        self.session.send("Page.stopScreencast")

    def encode(self, out: Path) -> None:
        if len(self.frames) < 2:
            sys.exit("The screencast captured no frames.")
        listing = self.folder / "frames.txt"
        lines = []
        stamps = [t for _, t in self.frames] + [max(self.ended_at, self.frames[-1][1] + 1)]
        for (path, stamp), following in zip(self.frames, stamps[1:], strict=True):
            lines += [f"file '{path.name}'", f"duration {max(following - stamp, 0.001):.4f}"]
        lines.append(f"file '{self.frames[-1][0].name}'")
        listing.write_text("\n".join(lines) + "\n")
        out.parent.mkdir(parents=True, exist_ok=True)
        command = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-vf",
            "scale=1920:1080:flags=lanczos:in_range=pc:out_range=tv,format=yuv420p",
            "-color_range",
            "tv",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "22",
            "-movflags",
            "+faststart",
            str(out),
        ]
        subprocess.run(command, check=True)  # noqa: S603 - fixed argv


class Demo:
    """Moves the overlay cursor to each element before it acts, and shows captions."""

    def __init__(self, page: Page, cast: Screencast, stills: Path, pace: float = 1.0):
        self.page = page
        self.cast = cast
        self.stills = stills
        self.pace = pace

    def js(self, name: str, *args) -> object:
        return self.page.evaluate(f"(args) => window.__cco.{name}(...args)", list(args))

    def wait(self, seconds: float) -> None:
        self.page.wait_for_timeout(seconds * 1000 * self.pace)

    def caption(self, step: str, title: str, sub: str = "", hold: float = 0) -> None:
        self.js("caption", step, title, sub)
        self.wait(0.4 + hold)

    def point(self, target: Locator) -> None:
        target.scroll_into_view_if_needed()
        box = target.bounding_box()
        if box is None:
            sys.exit(f"Not visible: {target}")
        self.js("move", box["x"] + min(box["width"] / 2, 60), box["y"] + box["height"] / 2)
        self.wait(0.85)

    def click(self, target: Locator, pause: float = 0.5) -> None:
        self.point(target)
        self.js("ripple")
        target.click()
        self.js("raise")  # above a dialog that the click opened
        self.wait(pause)

    def type(self, target: Locator, text: str) -> None:
        self.click(target, pause=0.2)
        target.press_sequentially(text, delay=75)
        self.wait(0.3)

    def scroll(self, y: int, pause: float = 1.2) -> None:
        self.js("scrollTo", y)
        self.wait(pause)

    def nav(self, name: str) -> None:
        self.click(self.page.get_by_role("link", name=name, exact=True), pause=1.0)

    def still(self, name: str) -> None:
        """Save a still for the deck, without the caption or cursor."""
        self.page.wait_for_timeout(1500)  # chart animations
        self.cast.paused = True
        self.page.add_style_tag(content="#cco-caption,#cco-cursor,#cco-badge{visibility:hidden}")
        self.page.screenshot(path=self.stills / f"demo-{name}.png")
        self.page.evaluate(
            "() => document.querySelectorAll('style:not(#cco-style)').forEach(s => "
            "s.textContent.includes('#cco-caption,#cco-cursor') && s.remove())"
        )
        self.cast.paused = False

    def upload(self, filename: str) -> None:
        with self.page.expect_file_chooser() as chooser:
            self.click(self.page.get_by_role("button", name="Choose file"), pause=0.1)
        chooser.value.set_files(SAMPLES / filename)
        result = self.page.locator("[aria-live=polite]").filter(has_text=filename)
        expect(result.get_by_text("rows ingested")).to_be_visible(timeout=60_000)
        self.wait(0.6)


def tour(demo: Demo, page: Page, base_url: str, poster: Path, api: Api) -> None:
    host = base_url.split("//", 1)[-1]
    demo.js("badge", f"LIVE  {host}")
    demo.js(
        "card",
        "Cloud Cost Optimizer",
        "Find cloud waste, put a price on it, and generate a safe fix",
        ["Product demo on the live deployment", base_url],
        [
            "AWS + Azure billing",
            "Inventories and live scan",
            "11 rules",
            "Safe remediation scripts",
        ],
    )
    demo.wait(5.5)
    demo.js("hideCard")
    demo.caption(
        "Start", "An empty project: no billing data, no inventory, no findings yet", hold=3
    )

    # Upload: billing first, then the inventories that show resource state.
    demo.nav("Data Sources")
    demo.caption(
        "1",
        "Upload a billing export. CCO detects the format from the header row.",
        "AWS CUR (legacy and 2.0), FOCUS, Azure cost exports. CSV, gzip, or JSON.",
    )
    demo.upload("aws_cur2_2026-11.csv.gz")
    demo.wait(2.5)
    demo.caption(
        "2",
        "Upload the AWS inventory: the resource state a bill cannot show",
        "An unattached volume costs the same on the bill as an attached one.",
    )
    demo.upload("aws_inventory.json")
    demo.wait(2.5)
    demo.caption("3", "The same for Azure: a cost export and an inventory")
    demo.upload("azure_cost_export_2026-11.csv")
    demo.upload("azure_inventory.json")
    demo.wait(1.5)
    demo.caption(
        "4",
        "The same file twice is refused, by its SHA-256 hash",
        "You can replace it on purpose; nothing is counted twice.",
    )
    with page.expect_file_chooser() as chooser:
        demo.click(page.get_by_role("button", name="Choose file"), pause=0.1)
    chooser.value.set_files(SAMPLES / "aws_inventory.json")
    expect(page.get_by_role("button", name="Upload again and replace it")).to_be_visible()
    demo.wait(3)
    table = page.get_by_role("heading", name="Uploaded files")
    table.evaluate("el => el.scrollIntoView({behavior: 'smooth', block: 'start'})")
    demo.wait(1.2)
    demo.point(table)
    demo.caption("5", "Every upload is listed, and each one starts an analysis run", hold=2.5)
    demo.still("data-sources")

    # Overview: the money.
    demo.scroll(0, pause=0.4)
    demo.nav("Overview")
    expect(page.get_by_text("Monthly waste", exact=True)).to_be_visible()
    totals = api.summary()
    demo.caption(
        "6",
        f"{totals['open_findings']} findings: {money(totals['total_monthly_waste'])} USD a month, "
        f"{money(totals['annual_waste'])} USD a year",
        "Billed cost when the bill covers the resource, a list-price estimate otherwise.",
    )
    demo.wait(1.5)
    demo.page.screenshot(path=poster, type="jpeg", quality=88)
    demo.wait(1.5)
    demo.click(page.get_by_role("button", name="Region", exact=True), pause=1.8)
    demo.click(page.get_by_role("button", name="Provider", exact=True), pause=0.8)
    demo.caption("7", "The top findings by monthly cost, and daily spend by service", hold=0.5)
    demo.scroll(520, pause=2.5)
    demo.scroll(1100, pause=2.5)
    demo.still("overview-bottom")
    demo.scroll(0, pause=0.8)

    # Findings: filter, search, open one.
    demo.nav("Findings")
    expect(page.locator("tbody tr").first).to_be_visible()
    demo.caption("8", "Every finding with its rule, region, severity, and monthly cost", hold=2.5)
    provider = page.locator("label", has_text="Provider").locator("select")
    demo.point(provider)
    provider.select_option("aws")
    demo.wait(1.8)
    search = page.get_by_placeholder("Resource ID or name")
    demo.caption("9", "Filter by provider, rule, region, cost, or status, and search by ID or name")
    demo.type(search, "old")
    search.press("Enter")
    demo.wait(2.5)
    search.fill("")
    search.press("Enter")
    demo.wait(1.0)
    provider.select_option("")
    expect(page.get_by_text("1-19 of 19")).to_be_visible()
    demo.wait(1.2)

    demo.caption(
        "10",
        "Open a finding: its evidence, cost basis, and recommended action",
        "Unattached gp3 volume, 100 GB: 8.00 USD billed over 30 days.",
    )
    row = page.get_by_role("link").filter(has=page.locator('[title="vol-0a1b2c3d4e5f60718"]'))
    demo.click(row, pause=1.0)
    drawer = page.get_by_role("dialog")
    expect(drawer.get_by_text("aws ec2 delete-volume", exact=False).first).to_be_visible()
    demo.wait(2.5)
    remediation = drawer.get_by_role("heading", name="Remediation")
    remediation.evaluate("el => el.scrollIntoView({behavior: 'smooth', block: 'start'})")
    demo.wait(1.2)
    demo.caption(
        "11",
        "The fix: precheck, backup, action, verify, with the risk and the rollback",
        "As AWS CLI, as a dry run, or as boto3. Every ID is validated and shell-quoted.",
    )
    demo.still("finding-fix")
    demo.click(drawer.get_by_role("tab", name="Dry run"), pause=1.6)
    demo.click(drawer.get_by_role("tab", name="SDK"), pause=1.6)
    demo.click(drawer.get_by_role("tab", name="CLI"), pause=0.6)
    demo.click(drawer.get_by_role("button", name=re.compile(r"^Copy step")).first, pause=1.4)
    page.keyboard.press("Escape")
    demo.wait(0.6)

    # Triage.
    demo.caption("12", "Triage: acknowledge a finding, or suppress it with a reason")
    nat = page.get_by_role("link").filter(has=page.locator('[title="nat-0a1b2c3d4e5f67890"]'))
    demo.click(nat, pause=1.0)
    demo.click(drawer.get_by_role("button", name="Acknowledge"), pause=0.4)
    expect(drawer.get_by_text("acknowledged", exact=True).first).to_be_visible()
    demo.wait(1.2)
    page.keyboard.press("Escape")
    demo.wait(0.5)
    disk = page.get_by_role("link").filter(has=page.get_by_text("sql-backup-disk", exact=True))
    demo.click(disk, pause=1.0)
    demo.click(drawer.get_by_role("button", name="Suppress"), pause=0.4)
    demo.type(
        drawer.get_by_label("Why should CCO ignore this finding?"),
        "Kept on purpose: restore test each quarter",
    )
    demo.click(drawer.get_by_role("button", name="Suppress finding"), pause=0.4)
    expect(drawer.get_by_text("suppressed", exact=True).first).to_be_visible()
    demo.wait(1.5)
    page.keyboard.press("Escape")
    demo.wait(0.6)

    # Bulk remediation script.
    demo.caption(
        "13",
        "Select findings and download one remediation script",
        "The idle m5.xlarge, an unattached volume, an idle Elastic IP, an orphaned snapshot.",
    )
    for name in ("reporting-batch", "old-build-cache", "old-vpn-endpoint", "backup-701"):
        demo.click(page.get_by_role("checkbox", name=f"Select {name}"), pause=0.3)
    with page.expect_download() as download:
        demo.click(page.get_by_role("button", name=re.compile(r"^Download script")), pause=0.2)
    script = Path(download.value.path()).read_text()
    demo.wait(0.8)
    demo.js("showCode", "remediation-plan.sh  (4 findings)", script)
    demo.caption(
        "14",
        "Dry run by default: nothing changes until you set DRY_RUN=0",
        "CCO never runs it. You run it with your own credentials.",
    )
    demo.wait(1)
    for pattern, title, hold in (
        (
            r"DRY_RUN=\$\{DRY_RUN",
            "Dry run by default: nothing changes until you set DRY_RUN=0",
            2.5,
        ),
        (r"^# Finding .*AWS-EBS-UNATTACHED", "One block per finding, with its risk", 2.5),
        (r"if check available", "A precheck and a confirmation before each action", 2.5),
        (r"create-snapshot", "A backup snapshot before anything is deleted", 2.5),
        (r"stop-instances", "Idle instance: stop it. Starting it again undoes the fix", 2.5),
    ):
        if demo.js("focusCode", pattern):
            demo.caption("14", title, "CCO never runs it. You run it with your own credentials.")
            demo.wait(hold)
    demo.still("script")
    demo.js("hideCode")
    demo.wait(0.6)

    # After the fix.
    before = api.summary()["total_monthly_waste"]
    demo.nav("Data Sources")
    demo.caption(
        "15",
        "After the script ran: upload the next inventory (or scan again)",
        "aws_inventory_after_fix.json: 3 resources deleted, the idle instance stopped.",
    )
    demo.upload("aws_inventory_after_fix.json")
    demo.wait(2)
    demo.nav("Overview")
    after = api.summary()
    resolved = api.call("GET", "/analyses?page_size=1")["items"][0]["findings_resolved"]
    demo.caption(
        "16",
        f"{resolved} findings resolved as remediated: "
        f"{money(after['realized_monthly_savings'])} USD a month of realized savings",
        f"Monthly waste went from {money(before)} to {money(after['total_monthly_waste'])} USD.",
    )
    demo.wait(3.5)
    demo.still("overview-after-fix")
    demo.nav("Findings")
    resolved = page.get_by_role("checkbox", name="resolved", exact=True)
    demo.click(resolved, pause=2.5)
    demo.caption("17", "Resolved findings keep their history, with the reason", hold=2)
    demo.click(page.get_by_role("checkbox", name="resolved", exact=True), pause=0.5)

    # History and Rules.
    demo.nav("History")
    demo.caption(
        "18", "History: open waste and realized savings after every analysis run", hold=3.5
    )
    demo.still("history")
    demo.nav("Rules")
    demo.caption(
        "19",
        "11 detection rules, 7 for AWS and 4 for Azure, with the thresholds in effect",
        "Every threshold is an environment variable.",
        hold=2.5,
    )
    demo.scroll(600, pause=2)
    demo.scroll(0, pause=0.6)

    # Live scan.
    demo.nav("Data Sources")
    demo.caption(
        "20",
        "A read-only live scan of this AWS project",
        "Describe, Get, and List calls only, with the instance's read-only role.",
    )
    start = page.get_by_role("button", name="Start scan")
    if start.is_enabled():
        demo.click(start, pause=0.5)
        expect(page.get_by_text(re.compile(r"Found \d+ resources"))).to_be_visible(timeout=120_000)
    demo.wait(3)

    # API docs.
    demo.caption("21", "API first: every screen uses the documented REST API", hold=0.2)
    page.goto(base_url.rstrip("/") + "/docs")
    expect(page.locator(".swagger-ui .opblock").first).to_be_visible(timeout=30_000)
    demo.js("badge", f"LIVE  {host}")
    demo.caption(
        "21",
        "API first: every screen uses the documented REST API",
        "OpenAPI 3.1. The dashboard's TypeScript types are generated from it.",
    )
    demo.wait(2)
    demo.scroll(700, pause=2.5)
    demo.js("hideCaption")
    demo.js(
        "card",
        "Try it yourself",
        base_url,
        [
            "Demo data is loaded. Upload the files in samples/ to see detection work.",
            "Code, tests, deck, and prompt log: github.com/gunaas1993/cloud-cost-optimizer",
        ],
        ["410 backend tests, 98% coverage", "73 dashboard tests", "CI: 6 jobs, green"],
    )
    demo.wait(6)


def reset(api: Api) -> None:
    for ingestion in api.items("/ingestions"):
        api.call("DELETE", f"/ingestions/{ingestion['id']}")
    summary = api.summary()
    if summary["open_findings"] != 0:
        sys.exit(f"Reset left {summary['open_findings']} open findings.")
    print("reset: deleted every upload; 0 open findings")


def restore(api: Api) -> None:
    """Back to the documented demo state: the 19 findings, all open."""
    for ingestion in api.items("/ingestions"):
        if ingestion["filename"] not in DEMO_FILES:
            api.call("DELETE", f"/ingestions/{ingestion['id']}")
    api.call("POST", "/demo/seed")
    statuses = "status=acknowledged&status=suppressed"
    for finding in api.call("GET", f"/findings?page_size=100&{statuses}")["items"]:
        api.call("PATCH", f"/findings/{finding['id']}", {"status": "open"})
    summary = api.summary()
    print(
        f"restore: {summary['open_findings']} open findings, "
        f"{summary['total_monthly_waste']} USD a month"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--url", default=PUBLIC_URL, help=f"the CCO to record (default {PUBLIC_URL})"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "docs/deck/media/cco-demo.mp4")
    parser.add_argument("--stills", type=Path, default=ROOT / "docs/deck/img")
    parser.add_argument("--reset", action="store_true", help="delete every upload first")
    parser.add_argument("--headed", action="store_true", help="show the browser window")
    parser.add_argument("--pace", type=float, default=1.0, help="scale every pause (0.2 to test)")
    args = parser.parse_args()
    api = Api(args.url)
    if args.reset:
        reset(api)
    elif api.items("/ingestions"):
        sys.exit("The target already has uploads. Pass --reset to delete them first.")
    poster = args.out.with_name(args.out.stem + "-poster.jpg")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.stills.mkdir(parents=True, exist_ok=True)

    frames = Path(tempfile.mkdtemp(prefix="cco-demo-"))
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=not args.headed)
            context = browser.new_context(
                viewport=VIEWPORT, device_scale_factor=SCALE, accept_downloads=True
            )
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=args.url)
            context.add_init_script(OVERLAY_JS)
            page = context.new_page()
            page.goto(args.url)
            expect(page.get_by_role("link", name="Overview", exact=True)).to_be_visible()
            page.evaluate("() => window.__cco.card('Cloud Cost Optimizer', '', [], [])")
            page.wait_for_timeout(800)
            cast = Screencast(page, frames)
            cast.start()
            try:
                tour(Demo(page, cast, args.stills, args.pace), page, args.url, poster, api)
            except Exception:
                failure = Path(tempfile.gettempdir()) / "cco-demo-failure.png"
                page.screenshot(path=failure)
                print(f"The tour failed. The page at that moment: {failure}", file=sys.stderr)
                raise
            finally:
                cast.stop()
                browser.close()
        cast.encode(args.out)
    finally:
        shutil.rmtree(frames, ignore_errors=True)
        if args.reset:
            restore(api)
    size_mb = args.out.stat().st_size / 1_000_000
    print(f"wrote {args.out} ({size_mb:.1f} MB) and {poster.name}")


if __name__ == "__main__":
    main()
