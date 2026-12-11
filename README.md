# Cloud Cost Optimizer & Remediation Engine (CCO)

[![CI](https://github.com/gunaas1993/cloud-cost-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/gunaas1993/cloud-cost-optimizer/actions/workflows/ci.yml)

CCO finds the cloud resources you pay for but do not use: unattached disks, idle IP addresses, orphaned snapshots, idle or long-stopped machines, and idle load balancers and NAT gateways. It reads AWS and Azure billing exports, resource inventories, and a read-only live AWS scan. It puts a monthly price on each finding and generates the commands to remove it. **It never runs those commands itself.**

## For reviewers

| | |
|---|---|
| **Live app** | [http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com](http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com): demo data loaded, uploads and the live AWS scan enabled. Plain HTTP; it runs until the evaluation ends. |
| **Slides, with the demo video** | [gunaas1993.github.io/cloud-cost-optimizer/deck](https://gunaas1993.github.io/cloud-cost-optimizer/deck/) (arrow keys to move, F for full screen). Also as [PDF](docs/deck/deck.pdf) and [PowerPoint](docs/deck/deck.pptx) (the PowerPoint embeds the video). Source: [docs/deck/](docs/deck/). |
| **Demo video** | [cco-demo.mp4](https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4), 3 minutes, recorded on the live app by [scripts/demo/record_demo.py](scripts/demo/record_demo.py) |
| **Run it yourself** | [Quick start](#quick-start) (3 commands), [Docker](#docker-quick-start), or [deploy to AWS](#deploy-and-teardown-on-aws). The AWS runbook, from sign-in to teardown and closing the project: [specs/04-aws-runbook.md](specs/04-aws-runbook.md) |
| **Reviewing with an AI agent?** | Point it at [AGENTS.md](AGENTS.md): every link, a 5-minute check of each claim, and a map of the code. The build agent's own instructions are in [CLAUDE.md](CLAUDE.md). |
| **Submission summary** | [docs/submission.md](docs/submission.md) |
| **History from the start** | [prompts.md](prompts.md): every human prompt, verbatim, from the planning session through the build, with elapsed time. The plan it followed: [specs/](specs/) |

[![The demo video: upload, detect, fix, and confirm the savings](docs/deck/media/cco-demo-poster.jpg)](https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4)

**To see detection work on the live app,** upload files from [samples/](samples/) on the Data Sources page. Then upload [samples/aws_inventory_after_fix.json](samples/aws_inventory_after_fix.json), the inventory after the remediation script ran: 4 findings resolve as `remediated`, and 154.84 USD a month shows as realized savings. `POST /api/v1/demo/seed` puts the demo data back. To write your own inventory file, see [docs/inventory-format.md](docs/inventory-format.md).

## How it works

Four steps, from data to a fix:

1. **Ingest.** Upload AWS CUR (legacy or 2.0), FOCUS, or Azure cost exports, or an inventory file, or scan an AWS account read-only. Every source lands in one normalized schema.
2. **Detect.** 11 rules (7 AWS, 4 Azure) run after every upload or scan. Each finding moves through `open`, `acknowledged`, `suppressed`, and `resolved` across runs.
3. **Price.** Each finding gets a monthly cost: billed cost when a billing export covers the resource, otherwise a list-price estimate. When a resource disappears after remediation, its cost counts as realized savings.
4. **Fix.** For each finding, CCO generates prechecks, a backup, the action, and a verify step as AWS CLI, Azure CLI, and boto3 code. For several findings at once, it generates a bash script that defaults to a dry run.

![Overview page with demo data](docs/screenshots/overview.png)

| | |
|---|---|
| API | FastAPI on Python 3.12, under `/api/v1`, with OpenAPI docs at `/docs` |
| Dashboard | React 19, TypeScript, Vite, Tailwind, TanStack Query, Recharts, typed client generated from the OpenAPI document |
| Database | SQLite by default, PostgreSQL 16 in Docker. Alembic migrations. |
| Deploy | One EC2 instance with Terraform, Docker Compose on the instance |

## Contents

* [For reviewers](#for-reviewers)
* [Architecture](#architecture)
* [User journeys](#user-journeys)
* [Quick start](#quick-start)
* [Docker quick start](#docker-quick-start)
* [API examples](#api-examples)
* [Detection rules](#detection-rules)
* [Safety model](#safety-model)
* [Deploy and teardown on AWS](#deploy-and-teardown-on-aws)
* [Testing](#testing)
* [How this project was built with AI](#how-this-project-was-built-with-ai)
* [Limitations and next steps](#limitations-and-next-steps)

## Architecture

```mermaid
flowchart LR
  subgraph Inputs
    CUR["AWS CUR / FOCUS<br/>CSV, JSON, gzip"]
    AZ["Azure cost export<br/>CSV, JSON"]
    INV[Inventory JSON]
    AWS[("Your AWS account<br/>read-only boto3")]
  end
  subgraph Backend[FastAPI service]
    API["REST API /api/v1"]
    ING["Ingestion<br/>detect + parse + normalize"]
    SCAN[Live AWS scanner]
    RULES[Rules engine]
    COST[Cost attribution]
    REM[Remediation generator]
  end
  DB[("PostgreSQL / SQLite")]
  UI[React dashboard]

  CUR --> API
  AZ --> API
  INV --> API
  API --> ING --> DB
  API --> SCAN
  AWS --> SCAN --> DB
  DB --> RULES --> COST --> DB
  API --> REM
  DB --> REM
  UI -->|generated typed client| API
```

The REST API is the product, and the dashboard is one client of it. Every upload or scan starts an analysis run, which evaluates every enabled rule in one transaction and updates findings by fingerprint. [docs/architecture.md](docs/architecture.md) explains the design for human readers: the module map, every journey's sequence diagram, the data flows, and the main decisions. The full specification is in [specs/](specs/).

## User journeys

Each journey has a product-view diagram (what the user does) and a solution sequence (which endpoint, service, and table each step uses) in the design.

| ID | Journey | Persona | Outcome | Diagrams |
|---|---|---|---|---|
| J1 | Explore with demo data | FinOps analyst, reviewer | The dashboard shows sample waste across AWS and Azure | [product](specs/02-design.md#22-j1-explore-with-demo-data), [solution](specs/02-design.md#121-j1-solution-explore-with-demo-data) |
| J2 | Upload a billing export or inventory | FinOps analyst | Costs or resources are stored and waste is detected again | [product](specs/02-design.md#23-j2-upload-a-billing-export-or-inventory), [solution](specs/02-design.md#122-j2-solution-upload-a-billing-export) |
| J3 | Scan a live AWS project | Platform engineer | The inventory is refreshed from AWS and findings are updated | [product](specs/02-design.md#24-j3-scan-a-live-aws-project), [solution](specs/02-design.md#123-j3-solution-scan-a-live-aws-project) |
| J4 | Investigate a finding and copy the fix | Platform engineer | The engineer has checked commands for one resource | [product](specs/02-design.md#25-j4-investigate-a-finding-and-copy-the-fix), [solution](specs/02-design.md#124-j4-solution-investigate-a-finding-and-copy-the-fix) |
| J5 | Remove waste in bulk and confirm savings | Platform engineer | The resources are removed, the findings resolve, and savings appear | [product](specs/02-design.md#26-j5-remove-waste-in-bulk-and-confirm-savings), [solution](specs/02-design.md#125-j5-solution-remove-waste-in-bulk-and-confirm-savings) |
| J6 | Triage a finding | Platform engineer | The finding is acknowledged or suppressed and keeps that status across runs | [product](specs/02-design.md#27-j6-triage-a-finding), [solution](specs/02-design.md#126-j6-solution-triage-a-finding) |
| J7 | Track savings over time | Engineering manager | Monthly waste, realized savings, and the trend | [product](specs/02-design.md#28-j7-track-savings-over-time), [solution](specs/02-design.md#127-j7-solution-track-savings-over-time) |

## Quick start

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 24, and `make`.

```bash
git clone https://github.com/gunaas1993/cloud-cost-optimizer.git && cd cloud-cost-optimizer
make install                  # backend (uv) and dashboard (npm) dependencies
CCO_DEMO_MODE=true make dev   # API on http://localhost:8000, dashboard on http://localhost:5173
```

Open http://localhost:5173 and click **Load demo data**. The demo loads one billing export per provider and both sample inventories, then runs an analysis: 19 open findings across AWS and Azure. The API docs are at http://localhost:8000/docs.

The database is a SQLite file, `backend/cco.db`. Settings are `CCO_*` environment variables or a `.env` file; [.env.example](.env.example) lists them, and design section 17 explains each one.

## Docker quick start

Needs Docker with Compose v2.

```bash
docker compose up --build -d   # the app on http://localhost:8000, with PostgreSQL 16
make smoke                     # or: build, start, and check health, demo seed, summary, and dashboard
```

The image builds the dashboard in a Node stage and runs the API and the built dashboard as a non-root user, with a health check. The app applies database migrations when it starts. Stop it with `docker compose down` (add `-v` to delete the database volume).

**Live AWS scan.** The container cannot see your `~/.aws` sign-in, so **Start scan** reports "No usable AWS credentials". To scan your account from the container, add the override file, which mounts `~/.aws` and sets `AWS_PROFILE=cco`:

```bash
aws login --profile cco
docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
```

Without Docker, start the API with the profile set: `AWS_PROFILE=cco CCO_DEMO_MODE=true make dev`.

## API examples

Every response is JSON except the plan script. Errors share one envelope, `{"error": {"code", "message", "details"}}`, and every response carries an `X-Request-ID` header that also appears in the JSON log line. Money values are strings with two decimals, such as `"112.40"`.

```bash
API=http://localhost:8000/api/v1

curl -s localhost:8000/healthz                       # {"status": "ok"}
curl -s $API/meta                                    # version, demo mode, accepted source types
curl -s -X POST $API/demo/seed                       # load the samples and run an analysis (demo mode)

# Upload a billing export or inventory. The format is detected; source_type overrides it.
curl -s -F file=@samples/aws_focus_2026-11.csv $API/ingestions

# The costliest open AWS findings, and one finding's remediation steps
curl -s "$API/findings?provider=aws&status=open&sort=-monthly_cost&page_size=5"
curl -s $API/findings/1/remediation

# Triage: acknowledge, or suppress with a reason
curl -s -X PATCH -H 'Content-Type: application/json' \
  -d '{"status": "suppressed", "reason": "Kept for the quarterly restore test"}' $API/findings/2

# One dry-run-by-default bash script for several findings
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"finding_ids": [1, 2, 3]}' $API/remediation-plans -o remediation-plan.sh

# Scan AWS read-only with your own credentials (AWS_PROFILE or the instance role), then poll it
curl -s -X POST -H 'Content-Type: application/json' -d '{"regions": ["eu-north-1"]}' $API/scans/aws
curl -s $API/scans/1

curl -s $API/summary                                 # KPIs, breakdowns, top 10 findings
curl -s $API/rules                                   # rules with the thresholds in effect
```

When `CCO_API_KEY` is set, every `/api/v1` call needs the header `X-API-Key: <key>`.

## Detection rules

"Needs" says which data a rule requires: an inventory (an uploaded inventory or a live scan), billing data, or either. Thresholds are environment variables (design section 8.3), and `GET /api/v1/rules` shows the values in effect.

| Rule | Resource | Condition (default thresholds) | Needs | Confidence | Fix |
|---|---|---|---|---|---|
| `AWS-EBS-UNATTACHED` | EBS volume | State is `available`, attached to nothing | Inventory | High | Snapshot, then delete |
| `AWS-EIP-IDLE` | Elastic IP | No association, or a billed `IdleAddress` usage type | Either | High | Release the address |
| `AWS-EC2-IDLE` | EC2 instance | Running, CPU average below 5% and peak below 15% over 14 days, with at least 7 days of data | Inventory | Medium | Stop, or resize |
| `AWS-EC2-STOPPED` | EC2 instance | Stopped more than 30 days while its volumes are still billed | Inventory | High | Create an AMI, then terminate |
| `AWS-SNAPSHOT-ORPHANED` | EBS snapshot | Older than 90 days, source volume gone, not used by an AMI | Inventory | Medium | Delete the snapshot |
| `AWS-ELB-IDLE` | ALB or NLB | No healthy targets, or billed hours with fewer than 1 LCU | Either | Medium | Delete the load balancer |
| `AWS-NAT-IDLE` | NAT gateway | Billed hours with less than 1 GB processed | Billing | Medium | Delete the gateway, release its IP |
| `AZ-DISK-UNATTACHED` | Managed disk | `diskState` is `Unattached` | Inventory | High | Snapshot, then delete |
| `AZ-PIP-UNASSOCIATED` | Public IP | No IP configuration | Inventory | High | Delete the public IP |
| `AZ-VM-STOPPED-NOT-DEALLOCATED` | Virtual machine | Stopped but not deallocated, so compute is still billed | Inventory | High | Deallocate |
| `AZ-SNAPSHOT-OLD` | Snapshot | Older than 90 days, source disk gone | Inventory | Medium | Delete the snapshot |

Severity follows the monthly cost: high from 100 USD, medium from 20 USD, low below that.

## Safety model

CCO is built so that using it cannot damage a cloud account.

* **Read-only.** The scanner's IAM policy ([scanner-readonly.json](infra/terraform/policies/scanner-readonly.json)) holds only `Describe*`, `Get*`, and `List*` actions, and a test fails if any other action appears.
* **Never execute.** CCO generates commands and scripts. It has no code path that runs them.
* **Validated, quoted identifiers.** Every resource ID and region must match a strict pattern for its type (for example, `vol-` followed by exactly 8 or 17 lowercase hex characters), or the finding gets `blocked=true` and no commands. Every value is shell-quoted even after it passes. The tests include injection cases such as `vol-1; rm -rf /`, `$(...)`, backticks, newlines, and Unicode digits.
* **Dry run by default.** The plan script prints commands and changes nothing unless `DRY_RUN=0`.
* **Precheck and confirm.** Before each action, the script checks that the resource is still in the state the finding saw, such as a volume still `available`, and asks `y/N`. A failed precheck skips that finding.
* **Backup before delete.** Volumes get a snapshot tagged `cco:backup-of` and instances an AMI before deletion, and the script stops if the backup fails.
* **Untrusted uploads.** Size limits (50 MB upload, 1 GB unpacked gzip), row-by-row validation, and no evaluation of file content.

[docs/live-demo.md](docs/live-demo.md) shows a real generated script and its dry-run and real output.

## Deploy and teardown on AWS

The deploy is one t3.small instance in the default VPC of `eu-north-1`, with an Elastic IP whose public DNS name is the URL. Port 80 is open to your current IP only, unless `PUBLIC_ACCESS=1` opens it to everyone, as for the evaluation instance above. There is no SSH, and the instance role can only read. First boot loads the demo data. The instance clones this repository and builds the image itself, so no registry is needed. It costs about 0.03 USD per hour.

```bash
make deploy                                  # terraform apply with your IP as a /32, then waits for /healthz
PUBLIC_ACCESS=1 make deploy                  # the same, open to everyone
AWS_PROFILE=cco scripts/demo/seed_waste.sh   # optional: 3 tagged demo waste resources (deploy with LIVE_DEMO_THRESHOLDS=1)
AWS_PROFILE=cco scripts/teardown.sh          # delete demo waste, backups, and the stack
make verify-teardown                         # prints CLEAN and exits 0 when nothing is left
```

See [specs/04-aws-runbook.md](specs/04-aws-runbook.md) for the full steps. Real runs from 2026-12-11:
* [docs/live-demo.md](docs/live-demo.md): scan, then remediate, then rescan.
* [docs/teardown-report.md](docs/teardown-report.md): deletion and verification.

| Live demo: 4 findings after the first scan | After remediation: 3 resolved, 3.78 USD a month realized |
|---|---|
| ![Live findings](docs/screenshots/live-1-findings.png) | ![Findings after the rescan](docs/screenshots/live-3-findings.png) |

## Testing

```bash
make test    # backend pytest and dashboard Vitest
make lint    # Ruff, oxlint with jsx-a11y, and the TypeScript type check
make smoke   # the Docker image against PostgreSQL
uv run scripts/screenshots.py   # browser journeys with Playwright (build the dashboard first)
uv run --project backend python scripts/perf_check.py   # requirement N1: ingest speed and API latency
```

| Suite | What it covers | Result |
|---|---|---|
| Backend, pytest | 410 tests: parsers for every format, each rule's positive and negative cases, pricing, validators and injection cases, templates, the generated script with a fake `aws` on `PATH`, every endpoint, the scanner against moto, and the [worked example](specs/02-design.md#18-worked-example-one-unattached-volume-end-to-end) replayed end to end | All pass, 98% line coverage, warnings are errors |
| Backend on PostgreSQL 16 | The same 410 tests on PostgreSQL | All pass |
| Golden dataset | `POST /demo/seed` must produce exactly the findings in [samples/EXPECTED_FINDINGS.md](samples/EXPECTED_FINDINGS.md), and the after-fix inventory must resolve exactly the 4 fixed ones | Pass |
| Dashboard, Vitest | 73 tests: formatters, filters in the URL, tables, the drawer, remediation tabs, copy, uploads, scans | All pass |
| Contract | CI regenerates `docs/openapi.json` and the TypeScript types and fails on any difference | Pass |
| Smoke and E2E | Docker image with PostgreSQL; Playwright journeys in a real browser; the demo video is a scripted Playwright run on the live app | Pass |
| Infrastructure | `terraform fmt` and `validate`, ShellCheck on every script | Pass |
| Performance (N1) | `scripts/perf_check.py`: a 100,000-row CUR upload, then `GET /findings` 200 times with 10,000 findings, in-process on a laptop | 2.7 s to ingest (target 30 s); p95 15 ms (target 300 ms) |

CI runs all of these on every push, except the Playwright journeys, the demo recording, and the performance check, which are run by hand.

## How this project was built with AI

This project was built for the Andela 2026 New Hire Challenge. One AI tool, Claude Code, wrote every file, including the code, tests, specs, scripts, Terraform, and these docs. The human did not edit any file. The human made decisions, reviewed checkpoints, and ran the AWS login.

* **Spec first.** A planning session wrote [specs/](specs/) before any code: a constitution of non-negotiable rules, requirements with IDs, the design with sequence diagrams, the ordered tasks with budgets and "done when" checks, the AWS runbook, and the session playbook. The build followed the task list in order, and each task's commit cites its requirements.
* **Audit log.** [prompts.md](prompts.md) records every human prompt verbatim with its time and the elapsed build time. A script in [.claude/hooks/](.claude/hooks/) appends each prompt, redacts anything that looks like an AWS credential, and keeps the build timer, which pauses between turns. It is a `UserPromptSubmit` hook; this build ran in a session started outside the folder, where the hook does not fire, so the agent ran the script with each prompt.
* **Tests before code** for parsers, rules, cost attribution, validators, and templates. A golden dataset pins the exact expected findings.
* **Review by agents.** Before any code, a review agent checked the design and found 12 issues to fix ([docs/reviews/design-review-0.md](docs/reviews/design-review-0.md)). After milestone M6 (the MVP and the live scanner), four review agents read the code and wrote comments only, and the building agent fixed all of them ([docs/reviews/code-review-1.md](docs/reviews/code-review-1.md)). The later Docker, Terraform, deploy, and demo work was checked by ShellCheck, `terraform validate`, the Docker smoke test, and the real AWS runs, not by a second agent review.

| Milestone | Budget, clock at end | Actual clock at end |
|---|---|---|
| M0 bootstrap to M5 dashboard (the MVP) | 4:30 | 1:03 |
| M6 live AWS scanner | 5:05 | 1:19 |
| Code review by 4 agents, all comments fixed | | 2:20 |
| M7 Docker, Terraform, deploy | 5:45 | 2:38 |
| M8 live demo | 6:10 | 2:42 |
| Public evaluation instance | | 3:54 |
| M9 docs, deck, and demo video | 6:45 | 4:33 |
| M10 teardown and closing the AWS project | 7:05 | after the evaluation |

## Limitations and next steps

Limitations:
* Billing exports are uploaded by hand; CCO does not read CUR files from S3.
* The live scan covers AWS only. Azure findings come from uploaded inventories.
* Analyses run on upload, on scan, or on request. There is no scheduler.
* "Idle" is the only rightsizing signal. CCO does not analyze Reserved Instances or Savings Plans.
* No users or roles. The optional API key protects the API, and the deployed demo relies on its security group.

Next steps:
* Pull CUR 2.0 files from S3 on a schedule.
* An Azure live scan with the Azure SDK.
* Scheduled scans, with Slack or email alerts for new high-severity findings.
* Rightsizing from CPU and memory metrics.
* Multi-account scans through AWS Organizations.

## License

MIT. See [LICENSE](LICENSE).
