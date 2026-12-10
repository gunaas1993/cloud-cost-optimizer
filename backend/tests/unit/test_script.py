"""Remediation plan script (T3.4, design section 18.7).

The first test compares the script with the one printed in the design. The rest run it
against a fake `aws` command on PATH and check which commands ran, in which order.
"""

import os
import re
import shutil
import subprocess
from datetime import UTC, datetime

import pytest

from app.remediation.generator import generate
from app.remediation.script import render
from tests.unit.test_templates import CASES, ROOT, finding

AT = datetime(2026, 12, 11, 9, 25, tzinfo=UTC)
STAMP = re.compile(r"^\[\d\d:\d\d:\d\d\] ", re.M)
FAKE_AWS = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_AWS_LOG"
case "$1 $2" in
  "ec2 describe-volumes")
    if [[ -n "${FAKE_GONE:-}" ]]; then
      echo "An error occurred (InvalidVolume.NotFound) when calling the DescribeVolumes operation" >&2
      exit 254
    fi
    echo "${FAKE_STATE:-available}" ;;
  "ec2 create-snapshot")
    if [[ -n "${FAKE_DENY_SNAPSHOT:-}" ]]; then
      echo "An error occurred (UnauthorizedOperation) when calling the CreateSnapshot operation" >&2
      exit 254
    fi
    echo '{"SnapshotId": "snap-0e1f2a3b4c5d6e7f8", "State": "pending"}' ;;
  "ec2 wait")
    if [[ "$3" == "snapshot-completed" && -n "${FAKE_WAIT_TIMEOUT:-}" ]]; then
      echo "Waiter SnapshotCompleted failed: Max attempts exceeded" >&2
      exit 255
    fi ;;
esac
"""
EBS_OPS = [
    "describe-volumes",
    "create-snapshot",
    "wait snapshot-completed",
    "delete-volume",
    "wait volume-deleted",
]


def design_block(after: str, lang: str) -> str:
    text = (ROOT / "specs" / "02-design.md").read_text()
    section = text.split("### 18.7", 1)[1].split(after, 1)[1]
    return re.search(rf"```{lang}\n(.*?)\n```", section, re.S).group(1)


def plan(*findings) -> str:
    return render([(f, generate(f)) for f in findings], AT)


@pytest.fixture
def run_script(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "aws"
    fake.write_text(FAKE_AWS)
    fake.chmod(0o755)
    script = tmp_path / "remediation-plan.sh"
    script.write_text(plan(CASES["AWS-EBS-UNATTACHED"]))
    log = tmp_path / "aws.log"

    def run(answer: str = "y", **env: str):
        log.write_text("")
        result = subprocess.run(
            ["bash", str(script)],
            input=answer + "\n",
            capture_output=True,
            text=True,
            timeout=30,
            env={"PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_AWS_LOG": str(log), **env},
        )
        calls = log.read_text().splitlines()
        ops = [" ".join(c.split()[1:3]) if c.split()[1] == "wait" else c.split()[1] for c in calls]
        return result, ops

    return run


def test_script_equals_the_one_in_design_18_7():
    assert (
        plan(CASES["AWS-EBS-UNATTACHED"]) == design_block("section 9.1, unchanged.", "bash") + "\n"
    )


def test_every_rule_produces_valid_bash(tmp_path):
    script = tmp_path / "all.sh"
    blocked = finding("AWS-EBS-UNATTACHED", "vol-0a1b2c3d; rm -rf /", fid=99)
    script.write_text(plan(*CASES.values(), blocked))
    subprocess.run(["bash", "-n", str(script)], check=True)
    if shutil.which("shellcheck"):
        subprocess.run(["shellcheck", "--shell=bash", str(script)], check=True)


@pytest.mark.parametrize("dry_run", [None, "1", "true", "yes"])
def test_dry_run_calls_nothing_and_prints_the_design_output(run_script, dry_run):
    result, ops = run_script(**({"DRY_RUN": dry_run} if dry_run else {}))
    assert result.returncode == 0, result.stderr
    assert ops == []
    expected = design_block("**Dry run (the default).**", "text").split("\n", 1)[1]
    assert STAMP.sub("", result.stdout) == STAMP.sub("", expected) + "\n"


def test_real_run_calls_the_five_commands_in_order(run_script):
    result, ops = run_script(DRY_RUN="0")
    assert result.returncode == 0, result.stderr
    assert ops == EBS_OPS
    assert result.stdout.rstrip().endswith("Finding 42: applied")


def test_any_answer_but_y_skips_after_the_precheck(run_script):
    result, ops = run_script("yes", DRY_RUN="0")
    assert result.returncode == 0
    assert ops == ["describe-volumes"]
    assert result.stdout.rstrip().endswith("Finding 42: skipped")


def test_precheck_mismatch_skips_the_finding(run_script):
    result, ops = run_script(DRY_RUN="0", FAKE_STATE="in-use")
    assert result.returncode == 0
    assert ops == ["describe-volumes"]
    expected = design_block("The precheck mismatch case:", "text")
    assert STAMP.sub("", result.stdout) == STAMP.sub("", expected) + "\n"


def test_deleted_volume_skips_the_finding(run_script):
    result, ops = run_script(DRY_RUN="0", FAKE_GONE="1")
    assert result.returncode == 0
    assert ops == ["describe-volumes"]
    assert "InvalidVolume.NotFound" in result.stdout
    assert result.stdout.rstrip().endswith("Finding 42: skipped")


def test_failed_backup_stops_before_the_delete(run_script):
    result, ops = run_script(DRY_RUN="0", FAKE_DENY_SNAPSHOT="1")
    assert result.returncode == 254
    assert ops == EBS_OPS[:2]
    assert "UnauthorizedOperation" in result.stderr


def test_waiter_timeout_stops_before_the_delete(run_script):
    result, ops = run_script(DRY_RUN="0", FAKE_WAIT_TIMEOUT="1")
    assert result.returncode == 255
    assert ops == EBS_OPS[:3]


def test_header_counts_savings_of_unblocked_findings_only():
    blocked = finding("AWS-EBS-UNATTACHED", "vol-bad id", fid=7, cost="50.00")
    script = plan(CASES["AWS-EBS-UNATTACHED"], CASES["AWS-NAT-IDLE"], blocked)
    assert "# Findings: 3 | Estimated monthly savings: 16.00 USD\n" in script
    assert (
        "# Finding 7: AWS-EBS-UNATTACHED skipped.\n"
        "# Blocked: resource_id does not match the EBS volume ID pattern.\n"
    ) in script
    assert "vol-bad id" not in script


@pytest.mark.parametrize(
    ("rule_id", "text"),
    [
        ("AWS-EC2-IDLE", "# Risk: low. Reversible: yes.\n"),
        ("AWS-EC2-STOPPED", "Reversible: only from the backup image.\n"),
        ("AZ-DISK-UNATTACHED", "Reversible: only from the backup snapshot.\n"),
        ("AWS-NAT-IDLE", "Reversible: no.\n"),
    ],
)
def test_reversible_line(rule_id, text):
    assert text in plan(CASES[rule_id])


def test_precheck_without_expected_output_runs_first_then_asks():
    script = plan(CASES["AWS-ELB-IDLE"])
    assert re.search(
        r"\nrun aws elbv2 describe-target-groups .*\nif confirm 'Apply finding 42 ", script
    )


def test_precheck_expecting_empty_output():
    assert "\nif check '' az network public-ip show " in plan(CASES["AZ-PIP-UNASSOCIATED"])


def test_blocked_reason_stays_one_line_with_one_period():
    from app.remediation.script import _one_line

    assert _one_line("Scan first.\nThen retry.") == "Scan first. Then retry."
