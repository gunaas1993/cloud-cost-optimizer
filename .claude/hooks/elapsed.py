#!/usr/bin/env python3
"""Build timer for the challenge.

The timer starts when the first build prompt is logged (see log_prompt.py) and is
stored in .claude/timer.json, which is committed so a resumed session keeps it.

Usage:
  python3 .claude/hooks/elapsed.py          # prints "Elapsed Time: Xh Ym"
  python3 .claude/hooks/elapsed.py --stop   # stops the timer at the end of the challenge
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
ROOT = HOOKS_DIR.parent.parent
TIMER_FILE = HOOKS_DIR.parent / "timer.json"


def now() -> datetime:
    return datetime.now(timezone.utc)


def load_timer() -> dict:
    if not TIMER_FILE.exists():
        return {}
    return json.loads(TIMER_FILE.read_text(encoding="utf-8"))


def save_timer(timer: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=TIMER_FILE.parent, prefix=".timer-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(timer, f, indent=2)
        f.write("\n")
    os.replace(tmp, TIMER_FILE)


def start_timer_if_needed(at: datetime) -> tuple[dict, bool]:
    """Return the timer, starting it at `at` if it has not started yet."""
    timer = load_timer()
    if timer.get("started_at"):
        return timer, False
    timer = {"started_at": at.isoformat(timespec="seconds"), "stopped_at": None}
    save_timer(timer)
    return timer, True


def elapsed_minutes(timer: dict, at: datetime | None = None) -> int | None:
    if not timer.get("started_at"):
        return None
    start = datetime.fromisoformat(timer["started_at"])
    end = datetime.fromisoformat(timer["stopped_at"]) if timer.get("stopped_at") else (at or now())
    return max(0, int((end - start).total_seconds() // 60))


def format_elapsed(minutes: int | None) -> str:
    if minutes is None:
        return "0h 0m"
    return f"{minutes // 60}h {minutes % 60}m"


def main(argv: list[str]) -> int:
    timer = load_timer()
    if "--stop" in argv:
        if not timer.get("started_at"):
            print("The timer has not started, so there is nothing to stop.", file=sys.stderr)
            return 1
        if not timer.get("stopped_at"):
            timer["stopped_at"] = now().isoformat(timespec="seconds")
            save_timer(timer)
    minutes = elapsed_minutes(timer)
    suffix = ""
    if minutes is None:
        suffix = " (timer not started)"
    elif timer.get("stopped_at"):
        suffix = " (timer stopped)"
    print(f"Elapsed Time: {format_elapsed(minutes)}{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
