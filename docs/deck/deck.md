---
marp: true
theme: default
size: 16:9
paginate: true
title: Cloud Cost Optimizer & Remediation Engine
style: |
  section { font-size: 24px; padding: 36px 56px; color: #1f2937; }
  h1 { font-size: 44px; color: #0f2a4a; }
  h2 { font-size: 34px; color: #0f2a4a; margin-bottom: 12px; }
  table { font-size: 17px; }
  th { background: #e8eef6; }
  code { font-size: 0.85em; }
  pre { font-size: 15px; line-height: 1.3; }
  .small { font-size: 18px; }
  .tiny { font-size: 15px; }
  .muted { color: #6b7280; }
  video { display: block; margin: 0 auto; width: 74%; border-radius: 10px; box-shadow: 0 8px 24px rgba(15,42,74,.25); }
  .links { font-size: 19px; line-height: 1.6; }
  section p:has(> img) { text-align: center; margin: 4px 0; }
  section.title { justify-content: center; }
  section.title h1 { font-size: 52px; }
---

<!-- _class: title -->
<!-- _paginate: false -->

# Cloud Cost Optimizer & Remediation Engine

### Find cloud waste, put a price on it, and generate a safe fix

Gunaalan Srinivasan · 11 December 2026
Andela 2026 New Hire Challenge
Tagle Tag: **The Connector**, AI readiness stage Foundation Practitioner

<span class="muted small">Live app: ec2-13-48-250-81.eu-north-1.compute.amazonaws.com<br/>Slides and demo video: gunaas1993.github.io/cloud-cost-optimizer/deck<br/>Code: github.com/gunaas1993/cloud-cost-optimizer</span>

---

## The problem

Cloud accounts keep paying for things nobody uses:

- a disk left behind when its server was deleted
- an Elastic IP that points at nothing: **3.65 USD a month**, every month
- snapshots of volumes that no longer exist
- machines left running idle, or stopped for months while their disks are still billed

**A billing export alone cannot say a disk is unattached.** The bill shows a volume costing 8 USD a month whether it is attached or not. You need the resource's state, from an inventory or a live scan, and the bill tells you what it costs.

---

## What CCO does

| 1. Ingest | 2. Detect | 3. Price | 4. Fix |
|---|---|---|---|
| AWS CUR (legacy and 2.0), FOCUS, and Azure cost exports. Inventory JSON. A read-only live AWS scan. | 11 rules (7 AWS, 4 Azure) after every upload or scan. Findings keep their status across runs. | Billed cost when the bill covers the resource, else a list-price estimate. Severity bands. Realized savings when waste disappears. | Prechecks, backup, action, and verify, as AWS CLI, Azure CLI, and boto3. One dry-run-by-default bash script for many findings. |

<br>

**CCO never runs a fix itself.** It is read-only by design: it generates the commands, and a person runs them with their own credentials.

---

## Product demo: the live deployment

<video controls preload="metadata" poster="media/cco-demo-poster.jpg" src="media/cco-demo.mp4"></video>

<div class="tiny muted" style="text-align:center">

Recorded on the public URL: upload 4 files → 19 findings → evidence and fix → triage → download the script → upload the inventory taken after the fix → 154.84 USD a month realized → History, Rules, a live AWS scan, the API docs. <a href="https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4">Open the video on its own</a>.

</div>

---

## Architecture

![bg right:62% fit](img/architecture.png)

- **API first.** FastAPI under `/api/v1`. The React dashboard is one client, with types generated from the OpenAPI document.
- **One database.** SQLite by default, PostgreSQL 16 in Docker. Alembic migrations.
- **Every upload or scan starts an analysis run.** One transaction evaluates every enabled rule and updates findings by fingerprint.

---

## User journeys

![bg right:58% fit](img/j5-product.png)

<div class="small">

| | Journey |
|---|---|
| J1 | Explore with demo data |
| J2 | Upload a billing export or inventory |
| J3 | Scan a live AWS project |
| J4 | Investigate a finding, copy the fix |
| **J5** | **Remove waste in bulk, confirm savings** |
| J6 | Triage a finding |
| J7 | Track savings over time |

</div>

<span class="tiny muted">Right: J5 in product view: select, download the script, run it, scan again, see savings. Every journey also has a solution sequence (design section 12).</span>

---

## How a request flows

![w:1150](img/module-map.png)

<div class="small">

- **Routers** validate input and map errors to one JSON envelope. **Services** own transactions. **Domain modules** (ingest, rules, pricing, remediation) are pure functions, tested without a database.
- The scanner is the only module that talks to AWS, and only with `Describe`, `Get`, and `List` calls.

</div>

---

## Data in: many formats, one schema

![bg right:60% fit](img/j2-solution.png)

<div class="small">

- **Four billing formats:** AWS CUR legacy, CUR 2.0, FOCUS 1.x, and Azure cost exports. CSV, JSON, or gzip. Detected from the header row.
- **Inventory JSON** (a documented CCO format) or a **live AWS scan**.
- Every row becomes a normalized `CostLineItem`. Resource keys are normalized, so a billing line, an inventory record, and a scanned resource match.
- Streams rows in batches of 1,000. Rejects bad rows with reasons, and refuses a file uploaded twice (SHA-256).

</div>

<span class="tiny muted">Right: J2, uploading a billing export, from the dashboard to the database.</span>

---

## Detection rules

<div class="tiny">

| Rule | Condition (default thresholds) | Needs | Confidence |
|---|---|---|---|
| `AWS-EBS-UNATTACHED` | Volume `available`, attached to nothing | Inventory | High |
| `AWS-EIP-IDLE` | No association, or billed `IdleAddress` | Either | High |
| `AWS-EC2-IDLE` | Running, CPU average < 5% and peak < 15% over 14 days, 7+ days of data | Inventory | Medium |
| `AWS-EC2-STOPPED` | Stopped > 30 days while its volumes are still billed | Inventory | High |
| `AWS-SNAPSHOT-ORPHANED` | > 90 days old, source volume gone, not used by an AMI | Inventory | Medium |
| `AWS-ELB-IDLE` | No healthy targets, or billed hours with < 1 LCU | Either | Medium |
| `AWS-NAT-IDLE` | Billed hours with < 1 GB processed | Billing | Medium |
| `AZ-DISK-UNATTACHED` | `diskState` is `Unattached` | Inventory | High |
| `AZ-PIP-UNASSOCIATED` | No IP configuration | Inventory | High |
| `AZ-VM-STOPPED-NOT-DEALLOCATED` | Stopped but not deallocated: compute still billed | Inventory | High |
| `AZ-SNAPSHOT-OLD` | > 90 days old, source disk gone | Inventory | Medium |

</div>

<span class="small">Every threshold is an environment variable, and `GET /api/v1/rules` shows the values in effect. Each rule is a small class in a registry, with a positive and a negative test.</span>

---

## Cost: what each finding is worth

- **Billed cost first.** When a billing export covers the resource, its cost is the resource's billed cost over the last 30 days of billing data.
- **List-price estimate otherwise.** A bundled price table covers EBS and snapshots by GB-month, EC2 by instance type, Elastic IPs, load balancers, NAT gateways, and the Azure equivalents. Each finding says which source it used.
- **Severity follows money:** high from 100 USD a month, medium from 20 USD, low below.
- **Realized savings:** when a finding resolves because its resource is gone, its monthly cost counts as saved.

From the live AWS demo: monthly waste went from **18.96 USD** to **15.23 USD**, and realized savings from **0.00** to **3.78 USD a month** (3.65 + 0.08 + 0.05).

---

## Safety model

<div class="small">

- **Read-only IAM policy**, and a test fails if any action is not `Describe`, `Get`, or `List`.
- **Never executes.** CCO has no code path that runs a fix.
- **Strict identifiers.** Each ID must match its pattern, or the finding is `blocked` with no commands. Every value is also shell-quoted. The tests cover `vol-1; rm -rf /`, `$(whoami)`, backticks, and newlines.
- **Dry run by default. Precheck and confirm** before each action. **Backup before delete.**

</div>

<div class="tiny muted">The generated script for finding 42 (design section 18.7), long lines wrapped:</div>

```bash
# Finding 42: AWS-EBS-UNATTACHED vol-0a1b2c3d4e5f60718 in us-east-1 (8.00 USD/month)
# Risk: medium. Reversible: only from the backup snapshot.
if check available aws ec2 describe-volumes --region us-east-1 \
     --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text \
  && confirm 'Apply finding 42 (AWS-EBS-UNATTACHED, vol-0a1b2c3d4e5f60718)?'; then
  run aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 \
    --description 'CCO backup before delete' --tag-specifications \
    'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
  run aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self \
    --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718
  run aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718
  run aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718
  finished 'Finding 42'
```

---

## API first

![bg right:48% fit](../screenshots/openapi-docs.png)

<div class="tiny">

| Endpoint | Purpose |
|---|---|
| `POST /ingestions` | Upload a billing export or inventory |
| `POST /scans/aws` | Start a read-only scan |
| `POST /analyses` | Run the rules now |
| `GET /findings` | Filter, sort, and page findings |
| `PATCH /findings/{id}` | Acknowledge, suppress, or reopen |
| `GET /findings/{id}/remediation` | Steps and commands for one finding |
| `POST /remediation-plans` | One bash script for many findings |
| `GET /summary` | KPIs and breakdowns |

</div>

<div class="small">

- FastAPI generates the OpenAPI 3.1 contract; the dashboard's TypeScript types are **generated** from it.
- **CI fails on contract drift.**

</div>

---

## Dashboard: Overview

![h:560](img/overview-top.png)

---

## Dashboard: a finding and its fix

![h:560](img/demo-finding-fix.png)

---

## Remove waste in bulk, then confirm the savings

<div class="small">

Select findings, download one script, run it with your own credentials, then upload the next inventory or scan again. Fixed resources resolve as `remediated`, and their cost counts as realized savings.

</div>

![w:560](img/demo-script.png) ![w:560](img/demo-overview-after-fix.png)

<div class="tiny">

Left: the plan script for 4 findings, dry run by default, with a precheck, a confirmation, and a backup before each delete. Right: after `samples/aws_inventory_after_fix.json`, 4 findings resolve as `remediated` and **154.84 USD a month** is realized. A golden test pins these numbers.

</div>

---

## Live AWS demo, 11 December 2026

<div class="tiny">

Terraform deploy to `eu-north-1`, 3 tagged waste resources, scan from the dashboard, download the script, run it with `DRY_RUN=1` then `DRY_RUN=0`, scan again.

</div>

**Before**

![w:780](img/live-before.png)

**After**

![w:780](img/live-after.png)

<div class="tiny">

18.96 USD a month of waste, including the idle CCO instance itself. After the script: 3 findings `resolved` as `remediated`, 3.78 USD a month realized, and the expected new finding for the script's backup snapshot.

</div>

---

## Quality

| Check | Result |
|---|---|
| Backend tests (pytest) | **410 pass**, **98% line coverage**, warnings fail the build |
| Same suite on PostgreSQL 16 | 410 pass |
| Golden dataset | `POST /demo/seed` gives exactly the 19 documented findings (416.48 USD a month); the after-fix inventory resolves exactly 4 |
| Worked example | Design section 18 replayed against moto, row for row |
| Dashboard tests (Vitest) | **73 pass**, plus oxlint with jsx-a11y and strict TypeScript |
| End to end | Playwright journeys in a real browser; the demo video is a scripted Playwright run on the live URL; Docker smoke test on PostgreSQL |
| Infrastructure | `terraform validate`, ShellCheck on every script |
| Performance (N1) | 100,000 CUR rows in 2.7 s; findings list p95 15 ms with 10,000 findings |
| Reviews | A design review before the build (12 fixes); 4 code review agents after M6, every comment fixed |

**CI runs 6 jobs on every push, and all are green.**

---

## Built with AI

<div class="small">

- **One tool, Claude Code, wrote every file.** The human edited nothing. The human decided, reviewed, and signed in to AWS.
- **Spec first.** A planning session wrote a constitution, requirements with IDs, a design with sequence diagrams, and an ordered task list with "done when" checks (about 3,300 lines) before any code.
- **Audit trail.** A prompt hook logs every prompt verbatim with the elapsed time, redacts credentials, and keeps a pausable build timer: 12 planning prompts and 14 build prompts.
- **What worked:** tests first for core logic, a golden dataset, review agents in parallel, and failing on warnings (that caught a leaked database connection).
- **What did not, at first:**
  - The first boot of a t3.small was throttled: standard CPU credits start at zero, so we switched to unlimited.
  - SSM Run Command is denied in this AWS project, so redeploys replace the instance instead.
  - A one-slice donut chart showed a gap.

</div>

---

## Timeline and cost

<div class="small">

| Milestone | Budget (clock at end) | Actual |
|---|---|---|
| M0 to M5: bootstrap to dashboard (the MVP) | 4:30 | **1:03** |
| M6 live AWS scanner | 5:05 | 1:19 |
| Code review by 4 agents, all fixed | | 2:20 |
| M7 Docker, Terraform, deploy | 5:45 | 2:38 |
| M8 live demo | 6:10 | 2:42 |
| M9 docs, deck, and demo video | 6:45 | **4:33** |
| M10 teardown and closing the AWS project | 7:05 | after the evaluation |

- **Demo AWS spend:** about 11 minutes of resources, under 0.02 USD, paid from Free plan credits.
- **Demo teardown verified:** `verify_teardown.sh` printed `CLEAN` for `eu-north-1`, `us-east-1`, and IAM.
- **Live for evaluators:** a public instance with the demo data, about 0.70 USD a day until the evaluation ends.
- **When the evaluation ends:** `teardown.sh` deletes the instance, `verify_teardown.sh` must print `CLEAN`, and the AWS project and its management account are closed.

</div>

---

## Limitations and next steps

| Today | Next |
|---|---|
| Billing exports are uploaded by hand | Pull CUR 2.0 from S3 on a schedule |
| Live scan covers AWS only | Azure live scan with the Azure SDK |
| Analyses run on upload, scan, or request | Scheduled scans with Slack alerts for new high-severity findings |
| "Idle" is the only rightsizing signal | Rightsizing from CPU and memory metrics |
| One account per scan | Multi-account scans through AWS Organizations |
| No users or roles; optional API key | Sign-in and per-team views |

<br>

**Repository:** github.com/gunaas1993/cloud-cost-optimizer · **Prompt log:** `prompts.md` · **Live demo:** `docs/live-demo.md`

---

## Try it yourself

<div class="links">

- **Live app:** http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com (demo data loaded; upload the files in `samples/`)
- **Slides and video:** https://gunaas1993.github.io/cloud-cost-optimizer/deck/
- **Code:** https://github.com/gunaas1993/cloud-cost-optimizer
- **Reviewing with an AI agent?** Point it at `AGENTS.md`: links, a 5-minute check of every claim, and a map of the code.
- **Run it locally:** `docker compose up --build -d`, then open http://localhost:8000 and click **Load demo data**.

</div>

<br>

<span class="small muted">Prompt log: `prompts.md` · Specs: `specs/` · AWS runbook: `specs/04-aws-runbook.md` · Live AWS demo evidence: `docs/live-demo.md` · Teardown: `docs/teardown-report.md`</span>
