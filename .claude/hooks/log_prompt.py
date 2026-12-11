#!/usr/bin/env python3
"""UserPromptSubmit hook: append each human prompt to prompts.md.

Each entry gets a number, a local timestamp, and the elapsed build time. The first
prompt it logs starts the build timer, and a prompt that arrives while the timer is
paused resumes it. Strings that look like AWS credentials are
redacted before anything is written. The hook never blocks a prompt: on any error it
tells the agent to append the prompt itself (CLAUDE.md, "Audit log").
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from elapsed import (  # noqa: E402
    ROOT,
    elapsed_minutes,
    format_elapsed,
    now,
    resume_timer,
    start_timer_if_needed,
)

PROMPTS_FILE = ROOT / "prompts.md"
BUILD_HEADING = "## Session 1: build"
HEADER = """# Prompt log

Every prompt the human sent to Claude Code for this project, verbatim and in order.
The `UserPromptSubmit` hook in `.claude/hooks/log_prompt.py` appends each build prompt.
Strings that look like AWS credentials are replaced with `[REDACTED ...]`.
"""

ACCESS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b")
LABELED_SECRET = re.compile(
    r"(?i)\b(aws_secret_access_key|aws_session_token|secret[_ ]access[_ ]key|session[_ ]token)"
    r"(\s*[:=]\s*|\s+)(['\"]?)[A-Za-z0-9/+=]{16,}\3"
)
BASE64_TOKEN = re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40,}(?![A-Za-z0-9/+=])")


def _redact_token(match: re.Match[str]) -> str:
    token = match.group(0)
    mixed = any(c.islower() for c in token) and any(c.isupper() for c in token) and any(c.isdigit() for c in token)
    # A 40-character mixed-case token is the shape of an AWS secret key. Much longer
    # ones are session tokens. Git SHAs and hashes are lowercase hex, so they stay.
    if mixed and (len(token) == 40 or len(token) >= 100):
        return "[REDACTED POSSIBLE AWS SECRET]"
    return token


def redact(text: str) -> str:
    text = ACCESS_KEY_ID.sub("[REDACTED AWS ACCESS KEY ID]", text)
    text = LABELED_SECRET.sub(r"\1\2[REDACTED]", text)
    return BASE64_TOKEN.sub(_redact_token, text)


def fenced(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text}\n{fence}"


def next_number(log: str) -> int:
    numbers = [int(n) for n in re.findall(r"^### (\d+) ", log, flags=re.M)]
    return max(numbers, default=0) + 1


def append_entry(prompt: str) -> tuple[int, str, str]:
    """Append the prompt to prompts.md. Returns its number, the elapsed time, and a timer note."""
    at = now()
    timer, started = start_timer_if_needed(at)
    timer, resumed = resume_timer(at)
    note = " The build timer started with this prompt." if started else ""
    note += " The paused build timer resumed with this prompt." if resumed else ""
    elapsed = format_elapsed(elapsed_minutes(timer, at))
    log = PROMPTS_FILE.read_text(encoding="utf-8") if PROMPTS_FILE.exists() else HEADER
    number = next_number(log)
    stamp = at.astimezone().strftime("%Y-%m-%d %H:%M %z")

    parts = [log.rstrip("\n"), ""]
    if BUILD_HEADING not in log:
        parts += [BUILD_HEADING, ""]
    parts += [f"### {number} · {stamp} · Elapsed {elapsed}", "", fenced(redact(prompt)), ""]
    PROMPTS_FILE.write_text("\n".join(parts), encoding="utf-8")
    return number, elapsed, note


def emit(context: str, system_message: str | None = None) -> None:
    out: dict = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}
    if system_message:
        out["systemMessage"] = system_message
    print(json.dumps(out))


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        prompt = str(payload.get("prompt") or "").strip("\n")
        if not prompt.strip():
            return 0
        number, elapsed, note = append_entry(prompt)
        emit(
            f"prompts.md: logged this prompt as entry {number}.{note} Elapsed Time: {elapsed}. "
            "End your turn by running `python3 .claude/hooks/elapsed.py --pause` and ending "
            "your response with the line it prints."
        )
    except Exception as exc:  # never block the human's prompt
        emit(
            f"The prompt-logging hook failed ({type(exc).__name__}: {exc}). Append this prompt to "
            "prompts.md yourself in the same format, and tell the human the hook failed.",
            system_message="Prompt-logging hook failed; Claude will append the prompt to prompts.md.",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
