"""The scanner's IAM policy is read-only and covers every call the scanner makes (T6.3)."""

import json
import re
from pathlib import Path

import app.scanners.aws as scanner

POLICY = (
    Path(__file__).resolve().parents[3]
    / "infra"
    / "terraform"
    / "policies"
    / "scanner-readonly.json"
)
READ_ONLY = ("Describe", "Get", "List")


def actions() -> list[str]:
    statements = json.loads(POLICY.read_text())["Statement"]
    return [action for s in statements for action in s["Action"]]


def test_every_action_is_read_only():
    statements = json.loads(POLICY.read_text())["Statement"]
    assert all(s["Effect"] == "Allow" for s in statements)
    for action in actions():
        assert "*" not in action, action
        assert action.split(":", 1)[1].startswith(READ_ONLY), f"{action} is not read-only"


def test_every_scanner_call_is_allowed():
    source = Path(scanner.__file__).read_text()
    calls = set(re.findall(r'"(ec2|elbv2|cloudwatch|sts)",\s*"([A-Z]\w+)"', source))
    assert len(calls) >= 10
    allowed = set(actions())
    for service, operation in calls:
        assert f"{scanner.IAM_PREFIX[service]}:{operation}" in allowed, operation
