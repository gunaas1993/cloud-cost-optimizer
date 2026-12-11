# Architecture: Cloud Cost Optimizer & Remediation Engine

This document explains how the Cloud Cost Optimizer (CCO) is built, for an engineer who is new to the project. It covers what the parts are, how a request moves through them, how waste is found and priced, how remediation commands are generated safely, and how the app was deployed to AWS and removed again.

CCO reads AWS and Azure billing exports, inventory files, and a live read-only scan of an AWS project. It finds orphaned and idle resources, prices each one, and generates the commands that remove it. It never runs those commands.

The full specification is in [`specs/02-design.md`](../specs/02-design.md). This document is a shorter, reader-first version of it. The diagrams here are copied from the design and checked against the code: endpoint paths in `backend/app/api/v1/` and `backend/app/main.py`, service classes and methods in `backend/app/services/`, and table names in `backend/app/models.py`.

## Contents

1. [Overview](#1-overview)
2. [Main decisions and why](#2-main-decisions-and-why)
3. [Module map](#3-module-map)
4. [Data model and sample records](#4-data-model-and-sample-records)
5. [User journeys (product view)](#5-user-journeys-product-view)
6. [Solution sequences: how each journey runs](#6-solution-sequences-how-each-journey-runs)
7. [Ingestion flow](#7-ingestion-flow)
8. [Rules and the analysis run](#8-rules-and-the-analysis-run)
9. [Finding lifecycle and landing decisions](#9-finding-lifecycle-and-landing-decisions)
10. [Cost attribution](#10-cost-attribution)
11. [Remediation generation](#11-remediation-generation)
12. [Worked example: one unattached volume, end to end](#12-worked-example-one-unattached-volume-end-to-end)
13. [Deployment and teardown on AWS](#13-deployment-and-teardown-on-aws)

## 1. Overview

CCO is one FastAPI service with a React dashboard. The service stores its data in PostgreSQL (in Docker and on AWS) or SQLite (local development and tests).

```mermaid
flowchart LR
  subgraph Inputs
    CUR[AWS CUR / FOCUS<br/>CSV, JSON, gzip]
    AZ[Azure cost export<br/>CSV, JSON]
    INV[Inventory JSON]
    AWS[(Your AWS account<br/>read-only boto3)]
  end
  subgraph Backend[FastAPI service]
    API[REST API /api/v1]
    ING[Ingestion<br/>detect + parse + normalize]
    SCAN[Live AWS scanner]
    RULES[Rules engine]
    COST[Cost attribution]
    REM[Remediation generator]
  end
  DB[(PostgreSQL / SQLite)]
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

A billing upload, from start to finish:

1. The dashboard sends the file to `POST /api/v1/ingestions`.
2. Ingestion detects the format, parses rows as a stream, and stores `cost_line_item` rows in batches of 1,000.
3. The ingestion service starts an analysis run.
4. The rules engine loads the current inventory and the billed cost per resource, evaluates every enabled rule, and upserts findings by fingerprint.
5. The dashboard refreshes the summary and the findings through the API.

Terms used in this document:

| Term | Meaning |
|---|---|
| Resource | One cloud object (a volume, an IP address, an instance), stored in the `resource` table from an inventory upload or a live scan |
| `resource_key` | A normalized name for a resource. Billing files and inventories name the same resource in different ways; the key lets CCO join them. |
| Rule | A small class that reads the inventory and costs, and returns a draft finding for each wasteful resource. There are 11 rules (7 AWS, 4 Azure). |
| Finding | One rule matching one resource, stored in the `finding` table with a status, a monthly cost, and evidence |
| Fingerprint | `provider:account_id:resource_key:rule_id`. The same resource and rule always give the same fingerprint, so later runs update the same finding. |
| Analysis run | One pass of every enabled rule over the stored data, in one transaction. It runs after each upload, scan, demo seed, or on request. |
| Remediation | The commands that fix one finding: precheck, backup, action, verify. Generated on each request, never stored, never run by CCO. |

## 2. Main decisions and why

| # | Decision | Reason |
|---|---|---|
| 1 | **API first.** Every function is a REST endpoint under `/api/v1`. The dashboard's TypeScript types are generated from the OpenAPI document, and a CI job fails if the committed types are out of date. | The brief asks for an API-first service, so the API is the product and the dashboard is one client of it. Generated types make a contract change break the build instead of the browser. |
| 2 | **SQLite by default, PostgreSQL in Docker, and both in CI.** SQLAlchemy 2.0 and Alembic give one code path. A CI job reruns the whole backend suite on PostgreSQL 16. | SQLite needs no setup for development and tests. PostgreSQL is the free production database the brief allows. Running both in CI catches dialect differences such as sort order (text sorts use `COLLATE "C"` on PostgreSQL). |
| 3 | **Rules are small pure classes in a registry.** Each rule reads a `RuleContext` and returns `FindingDraft` objects. It never touches the database, prices anything, or decides severity. | Rules are the core logic, and pure functions can be unit-tested with no database or network. Adding a rule means adding one class to the list, and `CCO_RULES_DISABLED` turns one off. |
| 4 | **Billing and inventory are joined by a normalized resource key.** | A billing export says what was paid but not whether a disk is attached. An inventory says the state but not the cost. CCO needs both, and they name resources differently (an ARN in one, a bare ID in the other). |
| 5 | **Billing cost first, then list-price estimates.** A finding uses its billed cost when billing rows exist. Otherwise it uses the bundled us-east-1 price table, labeled as an estimate. An unknown type gets `0.00` and the label `unknown`. | Billed cost is what the account actually paid. A new AWS project has almost no billing data, so a live scan still needs a price. A wrong guess would be worse than "unknown". |
| 6 | **Findings are upserted by fingerprint and resolve as `remediated` or `data_removed`.** | Triage status (acknowledged, suppressed) survives later runs. Realized savings count only findings whose resource CCO saw disappear or change, not findings whose data was deleted. |
| 7 | **Generate commands, never run them.** Every identifier must match a strict per-type pattern and is shell-quoted. If a value fails, no commands are produced. Scripts run as a dry run by default, run a live precheck, ask before each change, and back up before any delete. | Deleting cloud resources is the riskiest thing the product touches. CCO cannot do damage itself, and the engineer stays in control with their own credentials. Running remediation from the app is out of scope. |
| 8 | **Read-only IAM policy, checked by a test.** The instance role's scanner policy lists 11 actions, each a `Describe`, `Get`, or `List` call with no wildcard. `test_scanner_policy.py` fails if an action is not read-only, or if the policy and the scanner's real calls differ. | The constitution allows only read-only cloud permissions. A test keeps a later change from adding a write permission by accident. |
| 9 | **One process, one Uvicorn worker, process locks.** Scans run as FastAPI background tasks. A `threading.Lock` keeps analysis runs, and scans, from overlapping. | No requirement needs a job queue or a second worker. A lock is the smallest thing that prevents two runs from upserting the same findings at once. |
| 10 | **One EC2 instance that builds its own image.** Docker Compose runs the app and PostgreSQL on a single `t3.small`. There is no container registry, managed database, or managed container service. Terraform keeps its state locally. | Keep it small and inside the Free plan (target under USD 2 for the build and demo; the evaluation instance adds about 0.70 USD a day, prompt 12). There is nothing extra to create and delete, such as a registry or a state bucket. |
| 11 | **Default VPC, port 80 from the operator's /32 only, no SSH.** IMDSv2 is required, and the root volume is encrypted. The evaluation instance sets `public_access`, which opens port 80 to everyone (the human's choice, prompt 12). | No network resources to create or delete. By default only the operator can reach the dashboard. Shell access, if needed, goes through SSM Session Manager instead of an open port. |
| 12 | **Tags, plus teardown and verify scripts written before the first apply.** Every resource is tagged `project=cco`, demo waste also `cco:demo=true`, and remediation backups `cco:backup-of`. | The constitution requires a tested way to delete everything before anything exists. The verify script proves the project is empty, read-only. |

## 3. Module map

The backend has five layers. Domain code takes and returns plain data classes, so its unit tests need no database and no network.

| Layer | Package | Does | Does not |
|---|---|---|---|
| API | `app/api/v1` | Parse requests, call a service, map results to schemas | Hold business logic or SQL |
| Services | `app/services`, `app/demo.py` | Use cases: ingest a file, run a scan, run an analysis, change a finding's status, build remediation, build a summary | Know about HTTP |
| Domain | `app/ingest`, `app/rules`, `app/pricing.py`, `app/remediation` | Pure functions on plain data classes | Touch the database or network |
| Persistence | `app/models.py`, `app/db.py` | Tables and sessions | Hold business rules |
| Adapters | `app/scanners` | Call AWS and return plain data classes | Write to the database |

**Call path.** Each router module calls one service. The `meta` router's `POST /demo/seed` calls `demo.seed`, which drives IngestionService and AnalysisService. IngestionService and ScanService store resources through the shared `services.resources` helpers. Domain modules never call services.

```mermaid
flowchart TB
  subgraph API["1. API layer: app/api/v1 routers"]
    direction LR
    RI["ingestions<br/>/ingestions"]
    RS["scans<br/>/scans"]
    RA["analyses<br/>/analyses"]
    RF["findings<br/>/findings"]
    RP["remediation<br/>/remediation-plans"]
    RQ["insights<br/>/summary, /costs/trend, /rules"]
    RM["meta<br/>/meta, /demo/seed"]
  end
  subgraph SVC["2. Service layer: app/services and app/demo.py"]
    direction LR
    DM["demo.seed"]
    SI["IngestionService"]
    SS["ScanService"]
    SA["AnalysisService"]
    SF["FindingService"]
    SQ["SummaryService"]
    SR["services.resources<br/>upsert_resources, mark_unseen_gone"]
  end
  subgraph DOM["3. Domain layer (pure functions) and adapter"]
    direction LR
    ING["ingest: detect, parsers, inventory, keys"]
    SCA["scanners.aws (boto3, read-only)"]
    ENG["rules: registry and rules"]
    PRI["pricing: cost attribution"]
    REM["remediation: generator, validators, templates, script"]
  end
  RI --> SI
  RM --> DM
  DM --> SI
  DM --> SA
  RS --> SS
  RA --> SA
  RF --> SF
  RP --> SF
  RQ --> SQ
  SI --> ING
  SI --> SR
  SI -->|"after each upload"| SA
  SS --> SCA
  SS --> SR
  SS -->|"after each scan"| SA
  SA --> ENG
  SA --> PRI
  SF --> REM
```

The routes each router module serves:

| Router module | Routes (under `/api/v1`) | Service |
|---|---|---|
| `ingestions` | `POST /ingestions`, `GET /ingestions`, `GET /ingestions/{id}`, `DELETE /ingestions/{id}` | IngestionService |
| `scans` | `POST /scans/aws`, `GET /scans`, `GET /scans/{id}` | ScanService |
| `analyses` | `POST /analyses`, `GET /analyses` | AnalysisService |
| `findings` | `GET /findings`, `GET /findings/{id}`, `PATCH /findings/{id}`, `GET /findings/{id}/remediation` | FindingService |
| `remediation` | `POST /remediation-plans` | FindingService |
| `insights` | `GET /summary`, `GET /costs/trend`, `GET /rules` | SummaryService |
| `meta` | `GET /meta`, `POST /demo/seed` | `demo.seed` (settings only for `/meta`) |
| `main.py` | `GET /healthz`, `GET /readyz` (not under `/api/v1`) | None |

**Data path (writes).** Only services touch the database. SummaryService only reads.

```mermaid
flowchart LR
  SI["IngestionService"] -->|"insert, update, delete"| T1[("ingestion")]
  SI -->|"insert in batches of 1,000, delete rows the new period replaces"| T2[("cost_line_item")]
  SI -->|"upsert, mark gone (inventory upload)"| T3[("resource")]
  SS["ScanService"] -->|"upsert, mark gone"| T3
  SS -->|"insert, update"| T4[("scan")]
  SA["AnalysisService"] -->|"insert, update"| T5[("analysis_run")]
  SA -->|"insert, update, resolve"| T6[("finding")]
  SF["FindingService"] -->|"status change"| T6
```

Deleting an ingestion also deletes its `cost_line_item` rows and its uploaded `resource` rows, through `ON DELETE CASCADE` foreign keys.

| Table | Written by | When | Read by |
|---|---|---|---|
| `ingestion` | IngestionService | Every upload that passes the size and duplicate checks, and `DELETE /ingestions/{id}` | IngestionService |
| `cost_line_item` | IngestionService | Billing uploads, in batches of 1,000 rows | AnalysisService (cost index), SummaryService (spend trend) |
| `resource` | IngestionService (inventory upload), ScanService (live scan), both through `services.resources` | Inventory upload, scan | AnalysisService (rule context, and the `remediated` or `data_removed` decision) |
| `scan` | ScanService | Scan queued, running, finished | ScanService |
| `analysis_run` | AnalysisService | Every analysis run | AnalysisService (`list_runs`), IngestionService (`analysis_run_id`), SummaryService |
| `finding` | AnalysisService (insert, update, resolve), FindingService (status change) | Analysis run, `PATCH /findings/{id}` | FindingService, SummaryService |

Remediation steps and scripts are computed on each request from the `finding` row. They are never stored and never run.

## 4. Data model and sample records

There are six tables. In the diagram, "may match" between `resource` and `finding` is a match on `resource_key`, not a foreign key. Billing rows reach findings the same way.

```mermaid
erDiagram
  ingestion ||--o{ cost_line_item : contains
  ingestion ||--o{ resource : "inventory upload"
  scan ||--o{ resource : "live scan"
  ingestion |o--o{ analysis_run : "started"
  scan |o--o{ analysis_run : "started"
  analysis_run ||--o{ finding : "last seen in"
  resource ||--o{ finding : "may match"
```

The six sample rows below tell one story, which [section 12](#12-worked-example-one-unattached-volume-end-to-end) follows step by step: an unattached 100 GB gp3 volume named `old-build-cache`, in an example AWS account (`111111111111`) in us-east-1. The November CUR 2.0 export is uploaded, a live scan finds the volume, and analysis run 2 creates finding 42.

The counts and totals in the `ingestion`, `scan`, and `analysis_run` rows assume a full sample account, so they are illustrative. A test (`tests/test_worked_example.py`) compares the `cost_line_item`, `resource`, and `finding` rows with the code's output exactly, after replacing generated IDs and times.

How the rows link. Solid lines are foreign keys. Dashed lines match on `resource_key`.

```mermaid
flowchart LR
  ING["ingestion 1<br/>aws_cur2_2026-11.csv.gz"] -->|ingestion_id| CLI["cost_line_item 1207<br/>1 of 30 daily rows for the volume"]
  SCAN["scan 1<br/>us-east-1"] -->|scan_id| RES["resource 311<br/>vol-0a1b2c3d4e5f60718"]
  SCAN -->|scan_id| RUN["analysis_run 2<br/>trigger scan"]
  RUN -->|last_run_id| FND["finding 42<br/>AWS-EBS-UNATTACHED, open"]
  CLI -.->|"resource_key gives the cost"| FND
  RES -.->|"resource_key gives the state"| FND
```

Each row is shown as it stands right after run 2. Keys are column names, times are UTC, `Numeric` columns (money and quantities) are strings so no precision is lost, and JSON columns are nested JSON.

<details>
<summary><code>ingestion</code> 1: the uploaded CUR 2.0 file</summary>

```json
{
  "id": 1,
  "filename": "aws_cur2_2026-11.csv.gz",
  "source_type": "aws_cur2",
  "provider": "aws",
  "sha256": "1071c828843661efc4c33bc098289e1e89136864939dbb39cf28eff5389e4abe",
  "status": "completed",
  "rows_total": 1860,
  "rows_ingested": 1860,
  "rows_rejected": 0,
  "errors_sample": [],
  "period_start": "2026-11-01T00:00:00Z",
  "period_end": "2026-12-01T00:00:00Z",
  "created_at": "2026-12-11T09:00:05Z"
}
```

* `source_type`: format detection found `line_item_usage_type` in the header.
* `sha256`: the hash of the uploaded bytes, used for the duplicate check.
* `status`: `completed_with_errors` if some rows were rejected, `failed` if no row was valid.
* `errors_sample`: up to 50 entries such as `{"row": 418, "reason": "currency must be USD, found EUR"}`.

</details>

<details>
<summary><code>cost_line_item</code> 1207: one day of the volume's cost</summary>

```json
{
  "id": 1207,
  "ingestion_id": 1,
  "provider": "aws",
  "account_id": "111111111111",
  "usage_start": "2026-11-14T00:00:00Z",
  "usage_end": "2026-11-15T00:00:00Z",
  "service": "AmazonEC2",
  "usage_type": "USE1-EBS:VolumeUsage.gp3",
  "resource_id": "vol-0a1b2c3d4e5f60718",
  "resource_key": "vol-0a1b2c3d4e5f60718",
  "region": "us-east-1",
  "quantity": "3.333333",
  "unit": "GB-Mo",
  "cost": "0.266667",
  "currency": "USD",
  "charge_type": "usage",
  "tags": {"team": "ci"}
}
```

* One of the 30 daily rows for the volume, the one for 14 November.
* `service`: AWS bills EBS under `AmazonEC2`.
* `resource_id` is the value as written in the file. `resource_key` is the normalized key. A plain volume ID stays the same.
* `charge_type`: only `usage` rows count toward waste.
* `tags`: the file says `{"user_team": "ci"}`. The parser removes the `user_` prefix.

</details>

<details>
<summary><code>scan</code> 1: the live scan of us-east-1</summary>

```json
{
  "id": 1,
  "provider": "aws",
  "account_id": "111111111111",
  "regions": ["us-east-1"],
  "status": "succeeded",
  "resources_found": 37,
  "error": null,
  "started_at": "2026-12-11T09:05:01Z",
  "finished_at": "2026-12-11T09:05:40Z"
}
```

* `account_id` comes from `sts:GetCallerIdentity`, and `regions` from the request body.
* `status` moves from `queued` to `running` to `succeeded` or `failed`.
* On failure, `error` names what is missing, for example `AccessDenied: ec2:DescribeVolumes in us-east-1. Add it to the CCO read-only policy.`

</details>

<details>
<summary><code>resource</code> 311: the volume, as the scan saw it</summary>

```json
{
  "id": 311,
  "provider": "aws",
  "account_id": "111111111111",
  "resource_key": "vol-0a1b2c3d4e5f60718",
  "resource_id": "vol-0a1b2c3d4e5f60718",
  "resource_type": "ebs_volume",
  "region": "us-east-1",
  "name": "old-build-cache",
  "state": "available",
  "attached_to": null,
  "size_gb": 100,
  "created_at": "2026-03-02T10:00:00Z",
  "attributes": {"volume_type": "gp3", "iops": 3000},
  "metrics": {},
  "tags": {"Name": "old-build-cache", "team": "ci"},
  "source": "scan",
  "ingestion_id": null,
  "scan_id": 1,
  "first_seen_at": "2026-12-11T09:05:40Z",
  "last_seen_at": "2026-12-11T09:05:40Z",
  "gone": false
}
```

* Built from the `ec2:DescribeVolumes` response. `state: available` means no instance uses the volume, which is what the rule checks.
* `source` is `upload` for inventory files, which set `ingestion_id` instead of `scan_id`.
* `gone` becomes `true` when a later scan of this account and Region does not see the resource.

</details>

<details>
<summary><code>analysis_run</code> 2: the run the scan started</summary>

```json
{
  "id": 2,
  "trigger": "scan",
  "ingestion_id": null,
  "scan_id": 1,
  "status": "succeeded",
  "error": null,
  "findings_new": 7,
  "findings_resolved": 0,
  "findings_open": 12,
  "total_monthly_waste": "287.45",
  "realized_monthly_savings": "0.00",
  "params": {
    "billing_window_days": 30,
    "ec2_idle_cpu_avg_pct": 5,
    "ec2_idle_cpu_max_pct": 15,
    "ec2_idle_lookback_days": 14,
    "ec2_idle_min_days": 7,
    "ec2_stopped_days": 30,
    "snapshot_age_days": 90,
    "elb_idle_lcu_max": 1,
    "nat_idle_gb_max": 1,
    "rules_disabled": []
  },
  "started_at": "2026-12-11T09:05:41Z",
  "finished_at": "2026-12-11T09:05:42Z"
}
```

* `findings_open` and `total_monthly_waste` cover findings that are `open` or `acknowledged` after the run.
* `realized_monthly_savings` is the total for findings resolved as `remediated` at the end of the run.
* `params` records the thresholds in effect, so a run can be explained later.

</details>

<details>
<summary><code>finding</code> 42: the unattached volume</summary>

```json
{
  "id": 42,
  "fingerprint": "aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED",
  "rule_id": "AWS-EBS-UNATTACHED",
  "category": "unattached_storage",
  "provider": "aws",
  "account_id": "111111111111",
  "region": "us-east-1",
  "resource_key": "vol-0a1b2c3d4e5f60718",
  "resource_id": "vol-0a1b2c3d4e5f60718",
  "resource_type": "ebs_volume",
  "resource_name": "old-build-cache",
  "title": "Unattached gp3 volume, 100 GB",
  "status": "open",
  "status_reason": null,
  "severity": "low",
  "confidence": "high",
  "monthly_cost": "8.00",
  "cost_source": "billing",
  "evidence": [
    {"label": "State", "value": "available"},
    {"label": "Size", "value": "100 GB"},
    {"label": "Volume type", "value": "gp3"},
    {"label": "Cost basis", "value": "8.00 USD billed over 30 days"}
  ],
  "recommended_action": "Snapshot, then delete the volume",
  "first_seen_at": "2026-12-11T09:05:42Z",
  "last_seen_at": "2026-12-11T09:05:42Z",
  "resolved_at": null,
  "last_run_id": 2
}
```

* `monthly_cost`: 8.000010 USD billed over 30 days, times 30 / 30, rounded to cents. `cost_source` is `billing` because billing rows exist for the key. Under 20 USD, so `severity` is `low`.
* `evidence`: the rule writes the first three items. Cost attribution adds `Cost basis`.
* `status_reason` holds the engineer's reason, or `remediated` or `data_removed` when the finding resolves.

</details>

## 5. User journeys (product view)

These diagrams show what each user does in the dashboard and what CCO does in response. They treat CCO as one box. [Section 6](#6-solution-sequences-how-each-journey-runs) shows the same journeys inside the system.

| ID | Journey | Persona | Starts on | Outcome |
|---|---|---|---|---|
| J1 | Explore with demo data | FinOps analyst, reviewer | Overview (empty) | The dashboard shows sample waste across AWS and Azure |
| J2 | Upload a billing export or inventory | FinOps analyst | Data Sources | Costs or resources are stored and waste is detected again |
| J3 | Scan a live AWS project | Platform engineer | Data Sources | The inventory is refreshed from AWS and findings are updated |
| J4 | Investigate a finding and copy the fix | Platform engineer | Findings | The engineer has checked commands for one resource |
| J5 | Remove waste in bulk and confirm savings | Platform engineer | Findings | The resources are removed, the findings resolve, and savings appear |
| J6 | Triage a finding | Platform engineer | Findings | The finding is acknowledged or suppressed and keeps that status across runs |
| J7 | Track savings over time | Engineering manager | Overview, History | The manager sees monthly waste, realized savings, and the trend |

### J1: Explore with demo data

A first-time user sees an empty dashboard. One click loads sample billing exports and inventories for AWS and Azure and fills every page.

```mermaid
sequenceDiagram
  autonumber
  actor U as FinOps analyst
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  U->>UI: Open Overview
  UI->>CCO: Get summary
  CCO-->>UI: No data yet
  UI-->>U: Empty state with "Load demo data"
  U->>UI: Click "Load demo data"
  UI->>CCO: Load demo data
  CCO->>CCO: Store sample billing and inventory for AWS and Azure
  CCO->>CCO: Find waste with every rule
  CCO->>CCO: Price each finding
  CCO-->>UI: Analysis finished
  UI->>CCO: Get summary and spend trend
  CCO-->>UI: KPIs, breakdowns, top 10 findings
  UI-->>U: KPI cards, charts, top 10 table
```

### J2: Upload a billing export or inventory

The analyst uploads a file exported from AWS or Azure. CCO recognizes the format, stores the valid rows, reports the rejected rows, and detects waste again. An inventory JSON file follows the same journey, but CCO stores resources instead of costs.

```mermaid
sequenceDiagram
  autonumber
  actor U as FinOps analyst
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  U->>UI: Open Data Sources
  U->>UI: Drop a billing file (CSV, JSON, or gzip)
  UI->>CCO: Upload file
  CCO->>CCO: Check size and duplicates
  CCO->>CCO: Recognize the format
  CCO->>CCO: Read and check every row
  alt Format not recognized
    CCO-->>UI: Rejected, with the headers found
    UI-->>U: Error card: unknown format
  else Same file uploaded before
    CCO-->>UI: Duplicate, with the earlier upload
    UI-->>U: Notice with a link to the earlier upload
  else At least one valid row
    CCO->>CCO: Store costs
    CCO->>CCO: Find and price waste again
    CCO-->>UI: Rows stored, rows rejected, error samples
    UI-->>U: Result card and updated upload list
    U->>UI: Open Overview
    UI-->>U: Updated KPIs and spend trend
  end
```

### J3: Scan a live AWS project

The engineer starts a scan. CCO reads the AWS project with read-only calls, records what exists, and detects waste again. The dashboard polls until the scan finishes.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  participant AWS as Your AWS project
  U->>UI: Choose Regions, click "Start scan"
  UI->>CCO: Start AWS scan
  CCO-->>UI: Scan queued
  UI-->>U: Status: queued
  par Scan runs in the background
    CCO->>AWS: Read volumes, IPs, instances, metrics, snapshots, images, load balancers, NAT gateways (read-only)
    AWS-->>CCO: Resource details
    CCO->>CCO: Record inventory, mark missing resources as gone
    CCO->>CCO: Find and price waste again
  and Dashboard polls every 2 seconds
    UI->>CCO: Get scan status
    CCO-->>UI: running
  end
  alt Scan succeeded
    UI-->>U: "Succeeded: N resources" and a link to Findings
  else Credentials missing or permission denied
    UI-->>U: "Failed" with the missing credential or permission named
  end
```

### J4: Investigate a finding and copy the fix

The engineer narrows the findings list, opens one finding, reads the evidence and the cost, and copies a remediation command.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  U->>UI: Open Findings
  U->>UI: Filter AWS, minimum cost 20, sort by cost
  UI->>CCO: List findings with filters
  CCO-->>UI: One page of findings
  UI-->>U: Table sorted by monthly cost
  U->>UI: Click a finding
  UI->>CCO: Get the finding and its remediation
  CCO->>CCO: Check every identifier and Region
  alt All identifiers valid
    CCO->>CCO: Build steps: check, back up, act, verify
    CCO-->>UI: Steps in CLI, dry-run, and SDK form, with risk and rollback
    UI-->>U: Drawer with evidence, cost, remediation tabs
    U->>UI: Click "Copy" on a command
    UI-->>U: Command on the clipboard
  else An identifier fails its pattern
    CCO-->>UI: Remediation blocked, with the reason
    UI-->>U: Drawer explains why no commands were generated
  end
```

### J5: Remove waste in bulk and confirm savings

The engineer downloads one script for several findings, runs it from a terminal with their own credentials, and scans again. The findings resolve and realized savings go up. CCO never runs the commands.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  participant T as Engineer's terminal
  participant AWS as Your AWS project
  U->>UI: Select 3 findings, click "Download script"
  UI->>CCO: Create a remediation plan for 3 findings
  CCO->>CCO: Build one bash script, dry run by default
  CCO-->>UI: remediation-plan.sh
  UI-->>U: File downloaded
  U->>T: Run with DRY_RUN=1
  T-->>U: Prints each command, changes nothing
  U->>T: Run with DRY_RUN=0
  loop Each finding
    T->>U: Ask for confirmation
    U->>T: y
    T->>AWS: Back up, then delete or release (engineer's credentials)
    AWS-->>T: Done
  end
  Note over CCO,AWS: CCO never runs these commands. Its role cannot change resources.
  U->>UI: Start a new scan (journey J3)
  UI->>CCO: Start AWS scan
  CCO->>AWS: Read resources (read-only)
  CCO->>CCO: The 3 resources are gone, so their findings resolve
  UI-->>U: Findings show "resolved", realized savings go up
```

### J6: Triage a finding

The engineer marks a finding as acknowledged (will fix later) or suppressed (kept on purpose, with a reason). CCO keeps that status in later runs while the finding is still detected.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  U->>UI: Open a finding, click "Suppress"
  UI-->>U: Ask for a reason
  U->>UI: Enter "Kept for legal hold"
  UI->>CCO: Set status to suppressed, with the reason
  CCO->>CCO: Record status and reason
  CCO-->>UI: Updated finding
  UI-->>U: Row shows "suppressed", monthly waste drops
  Note over CCO: A later analysis run
  CCO->>CCO: Detects the finding again, keeps it suppressed
  opt Engineer changes their mind
    U->>UI: Click "Reopen"
    UI->>CCO: Set status to open
    CCO-->>UI: Updated finding
    UI-->>U: Row shows "open"
  end
```

### J7: Track savings over time

The manager checks how much waste is open, how much has been removed, and how that changed across analysis runs.

```mermaid
sequenceDiagram
  autonumber
  actor M as Engineering manager
  participant UI as Dashboard
  participant CCO as Cloud Cost Optimizer
  M->>UI: Open Overview
  UI->>CCO: Get summary
  CCO-->>UI: Monthly waste, annual waste, realized savings, breakdowns
  UI-->>M: KPI cards and charts
  M->>UI: Open History
  UI->>CCO: List analysis runs
  CCO-->>UI: Runs with open waste and realized savings
  UI-->>M: Runs table and trend chart
```

## 6. Solution sequences: how each journey runs

These are the same journeys inside the system. Each diagram follows the request from the UI event to the REST endpoint, through the service and domain modules, to the tables it reads and writes, and back to the screen. Participant names are the real router modules, service classes and methods, and table names. The dashboard uses TanStack Query; after every write it invalidates the affected queries, so the pages refetch.

Shared steps point to their detailed diagram instead of repeating it:

| Shared step | Detailed diagram |
|---|---|
| Upload and parsing | [Section 7](#7-ingestion-flow) |
| Rule evaluation and the analysis run | [Section 8](#8-rules-and-the-analysis-run) |
| Where findings land | [Section 9](#9-finding-lifecycle-and-landing-decisions) |
| Cost attribution | [Section 10](#10-cost-attribution) |
| Remediation and the plan script | [Section 11](#11-remediation-generation) |

### J1 solution: explore with demo data

`POST /demo/seed` is served by the `meta` router. It returns 404 unless `CCO_DEMO_MODE` is true. `demo.seed` loads four sample files with `force = true` (so a second seed replaces the first) and runs one analysis at the end.

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant UI as Dashboard (React)
  participant API as FastAPI /api/v1
  participant DM as demo.seed
  participant IS as IngestionService
  participant AS as AnalysisService
  participant SQ as SummaryService
  participant DB as Database
  U->>UI: Open Overview
  UI->>API: GET /summary
  API->>SQ: summary()
  SQ->>DB: SELECT aggregates FROM finding and analysis_run
  DB-->>SQ: No rows
  SQ-->>API: SummaryOut with zeros, last_analysis null
  API-->>UI: 200
  UI-->>U: Empty state with "Load demo data"
  U->>UI: Click "Load demo data"
  UI->>API: POST /demo/seed
  break CCO_DEMO_MODE is false
    API-->>UI: 404 error envelope
  end
  API->>DM: seed(session, analysis, clock, samples_dir)
  break A sample file is missing
    DM-->>API: NotFound, 404 error envelope
  end
  loop AWS CUR 2.0 file, Azure cost export, AWS inventory, Azure inventory
    DM->>IS: ingest(sample file, force = true, auto_analyze = false)
    IS->>DB: INSERT ingestion, then INSERT cost_line_item or UPSERT resource
  end
  DM->>AS: run(trigger = demo), waiting up to 60 seconds for a running analysis
  AS->>DB: INSERT analysis_run, INSERT finding rows, UPDATE analysis_run
  Note over AS,DB: Full analysis run: section 8
  AS-->>DM: AnalysisRunOut
  DM-->>API: AnalysisRunOut
  API-->>UI: 201 AnalysisRunOut
  UI->>UI: Invalidate summary, trend, findings, ingestions
  par Refetch the summary
    UI->>API: GET /summary
    API->>SQ: summary()
    SQ->>DB: SUM(monthly_cost) grouped by category, provider, region, account
    SQ-->>API: SummaryOut
    API-->>UI: 200
  and Refetch the spend trend
    UI->>API: GET /costs/trend for 30 days by service
    API->>SQ: cost_trend(days)
    SQ->>DB: SELECT usage_start, service, SUM(cost) FROM cost_line_item WHERE charge_type = usage, in the 30 days before the newest row, GROUP BY usage_start, service
    SQ-->>API: CostTrendOut
    API-->>UI: 200
  end
  UI-->>U: KPI cards, charts, top 10 findings
```

### J2 solution: upload a billing export

```mermaid
sequenceDiagram
  autonumber
  actor U as FinOps analyst
  participant UI as Dashboard (React)
  participant API as ingestions router
  participant IS as IngestionService
  participant ING as ingest (detect, parsers, keys)
  participant AS as AnalysisService
  participant DB as Database
  U->>UI: Drop aws_cur2_2026-11.csv.gz
  UI->>API: POST /ingestions (multipart file)
  API->>IS: ingest(file, filename, source_type none, force false)
  IS->>IS: Size limit and SHA-256 check (413 or 409)
  IS->>ING: detect(header row)
  ING-->>IS: aws_cur2
  IS->>DB: INSERT ingestion (pending)
  loop Batches of 1,000 valid rows
    IS->>ING: Parse rows, normalize resource keys
    ING-->>IS: CostLineItem rows and row errors
    IS->>DB: INSERT cost_line_item
  end
  IS->>DB: UPDATE ingestion (rows_ingested, rows_rejected, errors_sample, period, status)
  IS->>DB: DELETE earlier cost rows in the new period, COMMIT
  IS->>AS: run(trigger = ingestion), waiting up to 60 seconds for a running analysis
  AS->>DB: INSERT analysis_run, upsert finding, resolve missing, UPDATE analysis_run
  AS-->>IS: analysis_run_id
  IS-->>API: IngestionOut
  API-->>UI: 201 IngestionOut
  UI->>UI: Show the result card, invalidate ingestions, summary, findings
  UI-->>U: "N rows stored, M rejected" and error samples
  Note over API,DB: Step-by-step detail with every error branch: section 7
```

### J3 solution: scan a live AWS project

The router validates the Regions against `CCO_SCAN_REGIONS`, stores a queued scan, and returns 202 at once. The scan itself runs as a background task. It becomes `succeeded` only after its analysis run, so a dashboard that sees a finished scan also sees fresh findings.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard (React)
  participant API as scans router
  participant SS as ScanService
  participant SC as scanners.aws (boto3)
  participant AWS as AWS APIs (read-only role)
  participant AS as AnalysisService
  participant DB as Database
  U->>UI: Choose eu-north-1, click "Start scan"
  UI->>API: POST /scans/aws with regions eu-north-1
  break A Region is not in CCO_SCAN_REGIONS
    API-->>UI: 422 region_not_allowed
  end
  API->>SS: start(regions)
  SS->>DB: INSERT scan (queued)
  SS-->>API: ScanOut
  API->>API: Add run(scan_id) as a background task
  API-->>UI: 202 ScanOut
  par Background task after the response, one scan at a time
    SS->>DB: UPDATE scan (running)
    SS->>SC: collect(regions, now, lookback_days)
    SC->>AWS: sts GetCallerIdentity
    AWS-->>SC: Account ID
    loop Each Region
      SC->>AWS: ec2 DescribeVolumes, DescribeAddresses, DescribeInstances, DescribeSnapshots, DescribeImages, DescribeNatGateways
      SC->>AWS: elbv2 DescribeLoadBalancers, DescribeTargetGroups, DescribeTargetHealth
      SC->>AWS: cloudwatch GetMetricData: CPUUtilization (hourly Average), NetworkIn and NetworkOut (daily Sum), NAT gateway BytesInFromSource and BytesInFromDestination
      AWS-->>SC: Pages of results
    end
    SC-->>SS: ScanResult (account ID and ResourceRecord list)
    SS->>DB: upsert_resources: UPSERT resource by provider, account_id, resource_key. Set last_seen_at.
    SS->>DB: mark_unseen_gone: UPDATE resource SET gone = true for this account and Region where not seen
    SS->>DB: UPDATE scan (account_id, resources_found)
    SS->>AS: run(trigger = scan), waiting up to 10 minutes for a running analysis
    AS->>DB: INSERT analysis_run, upsert finding, resolve missing
    SS->>DB: UPDATE scan (succeeded), so a finished scan always has fresh findings
  and Dashboard polls every 2 seconds until the status is final
    UI->>API: GET /scans/{id}
    API->>SS: get(id)
    SS->>DB: SELECT scan
    API-->>UI: 200 ScanOut
  end
  UI-->>U: "Succeeded: N resources" and a link to Findings
  Note over SS,DB: NoCredentialsError or AccessDenied: UPDATE scan (failed, error names the credential or permission). No analysis run.
  Note over SS,DB: At startup, scans left queued or running by a restart are marked failed.
```

### J4 solution: investigate a finding and copy the fix

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard (React)
  participant API as findings router
  participant FS as FindingService
  participant RG as remediation.generator
  participant DB as Database
  U->>UI: Filter AWS, minimum cost 20, sort by cost
  UI->>API: GET /findings with provider aws, min_cost 20, sort -monthly_cost, page 1
  API->>FS: query(filters, sort, page, page_size)
  FS->>DB: SELECT COUNT(*) with the filters
  FS->>DB: SELECT finding with the same filters ORDER BY monthly_cost DESC, id DESC LIMIT 50
  DB-->>FS: Rows and total
  FS-->>API: Page of FindingOut
  API-->>UI: 200
  UI-->>U: Table
  U->>UI: Click finding 42
  par Load the finding
    UI->>API: GET /findings/42
    API->>FS: get(42)
    FS->>DB: SELECT finding WHERE id = 42
    API-->>UI: 200 FindingOut
  and Load the remediation
    UI->>API: GET /findings/42/remediation
    API->>FS: get_remediation(42)
    FS->>RG: generate(finding)
    Note over RG: Validate, quote, fill the template: section 11
    RG-->>FS: RemediationOut
    API-->>UI: 200 RemediationOut
  end
  UI-->>U: Drawer with evidence, cost source, remediation tabs
  U->>UI: Click "Copy"
  UI->>UI: navigator.clipboard.writeText(command)
  UI-->>U: "Copied"
```

### J5 solution: remove waste in bulk and confirm savings

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard (React)
  participant API as FastAPI /api/v1
  participant FS as FindingService
  participant RS as remediation.generator and remediation.script
  participant T as Terminal
  participant AWS as AWS
  participant SCAN as ScanService and AnalysisService
  participant DB as Database
  U->>UI: Select findings 7, 8, 9, click "Download script"
  UI->>API: POST /remediation-plans with finding_ids 7, 8, 9
  API->>FS: plan(7, 8, 9)
  FS->>DB: SELECT finding WHERE id IN (7, 8, 9)
  FS->>RS: Generate each remediation, then render the script
  Note over RS: Section 11
  RS-->>FS: Bash script text
  API-->>UI: 200 text/x-shellscript
  UI-->>U: Save remediation-plan.sh
  U->>T: DRY_RUN=1 bash remediation-plan.sh
  T-->>U: Commands printed, nothing changed
  U->>T: DRY_RUN=0 AWS_PROFILE=cco bash remediation-plan.sh
  T->>AWS: create-snapshot, delete-volume, release-address, delete-snapshot (engineer's credentials)
  AWS-->>T: OK
  U->>UI: Click "Start scan"
  UI->>API: POST /scans/aws
  API->>SCAN: Scan and analysis (J3 solution)
  SCAN->>DB: UPDATE resource SET gone = true for the 3 deleted resources
  SCAN->>DB: UPDATE finding 7, 8, 9 SET status resolved, status_reason remediated
  SCAN->>DB: UPDATE analysis_run SET findings_resolved, realized_monthly_savings
  UI->>API: GET /summary and GET /findings
  API-->>UI: Findings resolved, realized_monthly_savings higher
  UI-->>U: Findings show "resolved", savings KPI goes up
```

### J6 solution: triage a finding

`FindingService.set_status` allows only these changes: `open` to `acknowledged` or `suppressed`, `acknowledged` to `open` or `suppressed`, and `suppressed` to `open`. A `resolved` finding cannot be changed by hand. Suppressing needs a reason.

```mermaid
sequenceDiagram
  autonumber
  actor U as Platform engineer
  participant UI as Dashboard (React)
  participant API as findings router
  participant FS as FindingService
  participant AS as AnalysisService
  participant DB as Database
  U->>UI: Click "Suppress" on finding 42, enter a reason
  UI->>API: PATCH /findings/42 with status suppressed and reason "Kept for legal hold"
  API->>FS: set_status(42, suppressed, reason)
  FS->>DB: SELECT finding WHERE id = 42
  break Reason missing for suppressed, or a change the lifecycle does not allow
    FS-->>API: Unprocessable (reason_required or invalid_transition)
    API-->>UI: 422 error envelope
  end
  FS->>DB: UPDATE finding SET status = suppressed, status_reason = reason
  FS-->>API: FindingOut
  API-->>UI: 200 FindingOut
  UI->>UI: Update the row, invalidate the summary
  Note over AS,DB: Next analysis run (sections 8 and 9)
  AS->>AS: Rules produce a draft with finding 42's fingerprint again
  AS->>DB: UPDATE cost, evidence, last_seen_at. Keep status suppressed.
  Note over AS,DB: If the resource disappears, the run sets status resolved
```

### J7 solution: track savings over time

```mermaid
sequenceDiagram
  autonumber
  actor M as Engineering manager
  participant UI as Dashboard (React)
  participant API as FastAPI /api/v1
  participant SQ as SummaryService
  participant AS as AnalysisService
  participant DB as Database
  M->>UI: Open Overview
  UI->>API: GET /summary
  API->>SQ: summary()
  SQ->>DB: SUM(monthly_cost) WHERE status is open or acknowledged, grouped by category, provider, region, account
  SQ->>DB: SUM(monthly_cost) WHERE status is resolved and status_reason is remediated
  SQ->>DB: SELECT the latest analysis_run
  SQ-->>API: SummaryOut
  API-->>UI: 200
  UI-->>M: KPI cards and charts
  M->>UI: Open History
  UI->>API: GET /analyses page 1
  API->>AS: list_runs(page, page_size)
  AS->>DB: SELECT analysis_run ORDER BY started_at DESC
  AS-->>API: Page of AnalysisRunOut
  API-->>UI: 200
  UI-->>M: Runs table and a chart of total_monthly_waste and realized_monthly_savings per run
```

## 7. Ingestion flow

One billing upload, from the router to the database. A `break` block ends the request with the HTTP status shown.

```mermaid
sequenceDiagram
  autonumber
  participant R as ingestions router
  participant S as IngestionService
  participant D as ingest.detect
  participant P as ingest.parsers
  participant K as ingest.keys
  participant DB as Database
  participant A as AnalysisService
  Note over R: Middleware returns 413 at once when Content-Length is over the limit
  R->>S: ingest(file, filename, source_type, force)
  break source_type given but not a known value
    S-->>R: invalid_source_type, HTTP 422
  end
  S->>S: Stream to a temp file, count bytes, compute SHA-256
  break Size over CCO_MAX_UPLOAD_MB, or a gzip file unpacks past CCO_MAX_UNCOMPRESSED_MB
    S-->>R: PayloadTooLarge, HTTP 413
  end
  S->>DB: SELECT ingestion WHERE sha256 matches
  break Same hash exists and force is false
    S-->>R: Duplicate with the existing ID, HTTP 409
  end
  opt Same hash exists and force is true
    S->>DB: DELETE the earlier ingestion and its rows (cascade), in the same transaction
  end
  S->>D: detect(header row or JSON keys)
  D-->>S: source_type
  break No format matches
    S-->>R: unknown_format with the headers found, HTTP 422
  end
  S->>DB: INSERT ingestion (status pending)
  loop Each row, read as a stream
    S->>P: parse_row(raw row)
    P->>K: resource_key(raw resource ID)
    K-->>P: Normalized key
    P-->>S: CostLineItem, or RowError with row number and reason
    S->>S: Add to batch, or count as rejected and keep up to 50 samples
    opt Batch reaches 1,000 rows
      S->>DB: INSERT cost_line_item (batch)
    end
  end
  S->>DB: INSERT last batch, UPDATE ingestion (counts, period, status)
  S->>DB: DELETE earlier cost rows for the same provider and account inside the new period
  break No valid rows
    S-->>R: no_valid_rows, HTTP 422. Without force the failed ingestion is stored. With force, roll back so the earlier ingestion stays.
  end
  S->>DB: COMMIT
  S->>A: run(trigger = ingestion, ingestion_id), waiting up to 60 seconds for a running analysis
  A-->>S: analysis_run_id, or none if the wait ran out
  S-->>R: IngestionOut, HTTP 201
```

Points worth knowing:

* **Format detection** checks, in order: a JSON object with `schema_version` and `resources` (inventory), then CUR 2.0, legacy CUR, FOCUS, and Azure export headers. The first match wins. No match returns 422 `unknown_format` with the headers found.
* **Duplicates.** The SHA-256 of the bytes is unique. With `force=true`, the new upload replaces the earlier one in one transaction. If the new file has no valid rows, the transaction rolls back and the earlier ingestion stays.
* **Newest upload wins.** After a billing upload, the service deletes earlier cost rows for the same provider and account inside the new file's period. A re-delivered month, or the same costs in a second format, is never counted twice.
* **Inventory uploads** take the same path, except that `ingest.inventory` parses the file and the service upserts `resource` rows by (`provider`, `account_id`, `resource_key`). The file is a full snapshot of its account: uploaded resources of that account that it leaves out are marked `gone`, as a scan does.
* **Limits.** Middleware rejects a `Content-Length` over `CCO_MAX_UPLOAD_MB` at once. The service also counts bytes while streaming, and stops a gzip file that unpacks past `CCO_MAX_UNCOMPRESSED_MB`. File content is never evaluated as code.

## 8. Rules and the analysis run

### How the engine evaluates rules

Rules are pure functions. Each rule reads the `RuleContext` and returns `FindingDraft` objects. The analysis service prices the drafts, sets severity, and stores them after all rules have run.

```mermaid
flowchart TB
  START(["AnalysisService.run()"]) --> CTX["Build RuleContext"]
  CTX --> C1["resources_by_type: resource rows where gone = false"]
  CTX --> C2["CostIndex: usage cost and quantity per account, region, resource_key, and usage_type in the billing window"]
  CTX --> C3["thresholds from CCO_RULE_* settings, and now in UTC"]
  C1 --> LOOP
  C2 --> LOOP
  C3 --> LOOP
  LOOP{"Next enabled rule in the registry?"}
  LOOP -->|yes| EVAL["rule.evaluate(ctx)"]
  EVAL --> DRAFTS["FindingDraft list"]
  DRAFTS --> DEDUP["Drop drafts whose fingerprint was already produced"]
  DEDUP --> LOOP
  LOOP -->|no rules left| PRICE["Cost attribution for each draft (section 10)"]
  PRICE --> SEV["Severity from monthly cost (R4.5)"]
  SEV --> UPSERT["Upsert findings by fingerprint (section 9)"]
```

### Rule decision map

Which resource type each rule reads, and the condition that creates a finding. Billing-only branches work from cost rows alone, so they still produce findings when no inventory exists. A billing branch skips any key the inventory knows, so the inventory decides whenever it has the resource. `AWS-NAT-IDLE` has no inventory branch.

```mermaid
flowchart LR
  subgraph AWSINV["AWS rules that read inventory"]
    V["ebs_volume"] -->|"state is available"| R1["AWS-EBS-UNATTACHED"]
    E["elastic_ip"] -->|"no association"| R2["AWS-EIP-IDLE"]
    I["ec2_instance"] -->|"running, CPU average below 5 percent, CPU maximum below 15 percent, 7 or more days of data"| R3["AWS-EC2-IDLE"]
    I -->|"stopped for more than 30 days"| R4["AWS-EC2-STOPPED"]
    S["ebs_snapshot"] -->|"older than 90 days, source volume gone, no AMI uses it"| R5["AWS-SNAPSHOT-ORPHANED"]
    L["load_balancer"] -->|"application or network type, no healthy targets"| R6["AWS-ELB-IDLE"]
  end
  subgraph AWSBILL["AWS rules that read billing only"]
    B1["usage type contains IdleAddress"] --> R2
    B2["app/ or net/ load balancer hours billed, LCU sum below 1"] --> R6
    B3["NAT gateway hours billed, under 1 GB processed"] --> R7["AWS-NAT-IDLE"]
  end
  subgraph AZINV["Azure rules that read inventory"]
    AD["azure_disk"] -->|"diskState is Unattached"| R8["AZ-DISK-UNATTACHED"]
    AP["azure_public_ip"] -->|"no IP configuration"| R9["AZ-PIP-UNASSOCIATED"]
    AV["azure_vm"] -->|"stopped but not deallocated"| R10["AZ-VM-STOPPED-NOT-DEALLOCATED"]
    AS["azure_snapshot"] -->|"older than 90 days, source disk gone"| R11["AZ-SNAPSHOT-OLD"]
  end
```

The thresholds shown are the defaults. Each one is an environment variable (`CCO_RULE_*`, `CCO_BILLING_WINDOW_DAYS`), and every run records the values it used in `analysis_run.params`.

<details>
<summary>The complete <code>AWS-EBS-UNATTACHED</code> rule, as an example of the shape every rule has</summary>

```python
class EbsUnattachedRule:
    id = "AWS-EBS-UNATTACHED"
    provider = "aws"
    resource_type = "ebs_volume"
    title = "Unattached EBS volume"
    description = "An EBS volume that no instance uses. AWS bills it every hour."
    needs: Needs = "inventory"
    category: Category = "unattached_storage"
    confidence: Confidence = "high"
    recommended_action = "Snapshot, then delete the volume"
    thresholds: tuple[str, ...] = ()

    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]:
        for r in ctx.resources("ebs_volume"):
            if r.state != "available":
                continue
            volume_type = r.attributes.get("volume_type", "gp3")
            yield draft_from(
                self,
                r,
                title=f"Unattached {volume_type} volume, {r.size_gb} GB",
                evidence=[
                    Evidence("State", r.state),
                    Evidence("Size", f"{r.size_gb} GB"),
                    Evidence("Volume type", volume_type),
                ],
                estimate_inputs={"volume_type": volume_type, "size_gb": r.size_gb},
            )
```

</details>

### The analysis run

`AnalysisService.run` does all of this in one transaction:

1. Insert an `analysis_run` row with status `running`.
2. Build the `RuleContext`: live resources by type, every known resource key (including gone ones), the cost index, the thresholds, and the current time.
3. Evaluate every enabled rule. If two rules produce the same fingerprint, keep the first.
4. Price each draft, set its severity, and add a `Cost basis` evidence item ([section 10](#10-cost-attribution)).
5. Upsert each draft by fingerprint, and resolve active findings that were not produced ([section 9](#9-finding-lifecycle-and-landing-decisions)).
6. Store the counts and totals on the run and mark it `succeeded`. On any error, roll back, then store the run as `failed` with the error text in a separate transaction.

A process lock allows one run at a time. `POST /analyses` does not wait, so it returns 409 when a run is in progress. Uploads and the demo seed wait up to 60 seconds, and scans up to 10 minutes.

```mermaid
sequenceDiagram
  autonumber
  participant C as Caller
  participant A as AnalysisService
  participant DB as Database
  participant E as Rules engine
  participant P as pricing
  C->>A: run(trigger, ingestion_id, scan_id, wait_seconds)
  A->>A: Acquire the process lock, waiting up to wait_seconds
  break The lock is still held
    A-->>C: AnalysisInProgress (HTTP 409 for POST /analyses, which does not wait)
  end
  A->>DB: BEGIN, INSERT analysis_run (status running)
  A->>DB: SELECT resource (all rows: live rows feed the rules, every key feeds known_keys)
  A->>DB: SELECT account_id, MAX(usage_end) FROM cost_line_item WHERE charge_type = usage GROUP BY account_id
  loop Each account
    A->>DB: SELECT region, resource_key, usage_type, SUM(cost), SUM(quantity), MIN(usage_start), MAX(usage_end) FROM cost_line_item WHERE charge_type = usage AND usage_end after the window start GROUP BY the first three
  end
  DB-->>A: Resources and cost aggregates
  A->>E: evaluate_all(RuleContext)
  E-->>A: FindingDraft list, one per fingerprint
  loop Each draft
    A->>P: attribute_cost(draft, CostIndex)
    P-->>A: monthly_cost, cost_source
    A->>A: Severity from monthly_cost
  end
  A->>DB: SELECT finding WHERE fingerprint in drafts OR status is not resolved
  A->>DB: INSERT new findings as open. UPDATE seen findings (cost, evidence, last_seen_at, reopen if resolved)
  A->>DB: SELECT provider, account_id, resource_key FROM resource
  A->>DB: UPDATE findings not seen: status resolved, status_reason remediated or data_removed
  A->>DB: UPDATE analysis_run (succeeded, counts, totals), COMMIT
  A->>A: Release the lock
  A-->>C: AnalysisRunOut
  Note over A,DB: On any error: ROLLBACK, then store the run as failed with the error text in a separate transaction
```

## 9. Finding lifecycle and landing decisions

A finding moves between four statuses. Users move it between `open`, `acknowledged`, and `suppressed`. Analysis runs move it to and from `resolved`.

```mermaid
stateDiagram-v2
  [*] --> open: first detected
  open --> acknowledged: user acknowledges
  open --> suppressed: user suppresses with a reason
  acknowledged --> suppressed: user suppresses with a reason
  acknowledged --> open: user reopens
  suppressed --> open: user reopens
  open --> resolved: not detected in a later run
  acknowledged --> resolved: not detected in a later run
  suppressed --> resolved: not detected in a later run
  resolved --> open: detected again
```

Every run applies two decisions. The first covers fingerprints the rules produced in this run. The second covers active findings the rules did not produce. Findings that are already `resolved` and not produced again stay as they are. Findings of a disabled rule keep their status.

```mermaid
flowchart TB
  subgraph SEEN["Fingerprint produced in this run"]
    D["Draft with fingerprint F"] --> X{"A finding with fingerprint F exists?"}
    X -->|no| N["INSERT finding, status open"]
    X -->|"yes, status resolved"| RO["status open<br/>clear resolved_at and status_reason"]
    X -->|"yes, status open, acknowledged, or suppressed"| K["Keep status and status_reason"]
    N --> U["Set monthly_cost, cost_source, severity, evidence,<br/>last_seen_at, last_run_id"]
    RO --> U
    K --> U
  end
  subgraph UNSEEN["Active finding not produced in this run"]
    F2["Finding with status open, acknowledged, or suppressed,<br/>from an enabled rule"] --> Y{"A resource row with its provider, account_id,<br/>and resource_key still exists?"}
    Y -->|"yes: the resource is gone or changed"| REM["status resolved, status_reason remediated,<br/>resolved_at now"]
    Y -->|"no: inventory deleted, or billing-only finding"| DR["status resolved, status_reason data_removed,<br/>resolved_at now"]
  end
```

Which statuses count where:

| Status | Counts in monthly waste | Counts in realized savings |
|---|---|---|
| `open` | Yes | No |
| `acknowledged` | Yes | No |
| `suppressed` | No | No |
| `resolved` with `status_reason = remediated` | No | Yes |
| `resolved` with `status_reason = data_removed` | No | No |

The `remediated` versus `data_removed` split is what keeps realized savings honest. If someone deletes an inventory upload, its findings resolve, but CCO cannot confirm anything was fixed, so they do not count as savings.

## 10. Cost attribution

1. Look up billed `usage` cost for the finding's `resource_key` (and the alternate key for an Elastic IP, which billing can name by IP address or allocation ID) in the billing window. The window is the `CCO_BILLING_WINDOW_DAYS` days (default 30) that end at the latest `usage_end` in that account's data, not at today's date.
2. If cost exists: `monthly_cost = cost x 30 / days_covered`, computed with `Decimal` and rounded half up to cents. `cost_source = billing`.
3. Otherwise, call the estimator for the resource type with the rule's `estimate_inputs`, using the bundled us-east-1 price table. `cost_source = estimate`.
4. If no estimator applies (for example, an instance type not in the table): `monthly_cost = 0.00`, `cost_source = unknown`.
5. For `AWS-EC2-STOPPED`, the cost is that of the attached volumes that termination would delete, because a stopped instance has no compute charge.

```mermaid
flowchart TB
  D["FindingDraft"] --> K["Keys to look up: resource_key, plus the alternate key for an Elastic IP"]
  K --> STOP{"Rule is AWS-EC2-STOPPED?"}
  STOP -->|yes| VOLS["Use the keys of the attached volumes that termination deletes"]
  STOP -->|no| Q
  VOLS --> Q{"Usage cost for these keys in the billing window?"}
  Q -->|yes| BILL["monthly_cost = cost x 30 / days_covered<br/>cost_source = billing"]
  Q -->|no| EST{"Estimator for this resource type and inputs?"}
  EST -->|yes| E2["monthly_cost = unit price x GB, or hourly price x 730<br/>cost_source = estimate"]
  EST -->|"no, for example an unknown instance type"| UNK["monthly_cost = 0.00<br/>cost_source = unknown"]
  BILL --> SEV{"monthly_cost"}
  E2 --> SEV
  UNK --> SEV
  SEV -->|"100 USD or more"| H["severity high"]
  SEV -->|"20 to 99.99 USD"| M["severity medium"]
  SEV -->|"under 20 USD"| L["severity low"]
```

| Finding | Data found | Calculation | `monthly_cost` | `cost_source` | Severity |
|---|---|---|---|---|---|
| gp2 volume, 500 GB | 30 days billed, 50.00 USD in total | 50.00 x 30 / 30 | 50.00 | billing | medium |
| Idle Elastic IP | 20 days billed, 2.40 USD in total | 2.40 x 30 / 20 | 3.60 | billing | low |
| Stopped instance with a 200 GB gp3 volume | The volume is billed for 30 days, 16.00 USD in total | 16.00 x 30 / 30 | 16.00 | billing | low |
| Idle `m5.xlarge` | No billing rows | 0.192 x 730 | 140.16 | estimate | high |
| Live demo gp3 volume, 1 GB | No billing rows | 0.08 x 1 | 0.08 | estimate | low |
| Idle `x2iedn.xlarge` | No billing rows, type not in the price table | None | 0.00 | unknown | low |

The live demo ran in eu-north-1, so its estimates use us-east-1 prices and are approximate. The API and dashboard label them "estimate (us-east-1 list price)".

## 11. Remediation generation

CCO never makes up commands. It works like a form letter: fixed text with a few blanks, and each blank is filled only with a value that passed a check.

1. **One fixed recipe per rule.** Each of the 11 rules has one template in `remediation/templates/`, written from the AWS CLI and Azure CLI documentation. Every recipe has the same four parts: check, back up, fix, verify. Nothing is generated at run time, and no AI writes commands.
2. **The recipe has blanks.** The only blanks are the values that name the resource: its ID and Region, and for some rules an allocation ID or ARN.
3. **Each blank is checked before it is filled.** The value must match the exact pattern for its kind of ID; for example, a volume ID must be `vol-` followed by 8 or 17 hexadecimal characters. If any blank fails, CCO returns no commands at all.
4. **The blanks are filled.** Each value is passed through `shlex.quote`, then inserted into the fixed text.

```mermaid
flowchart LR
  F["Finding 42<br/>rule AWS-EBS-UNATTACHED<br/>vol-0a1b2c3d4e5f60718<br/>us-east-1"] --> R["1. Pick the recipe<br/>for the rule"]
  R --> C["2. Check each blank<br/>against its ID pattern"]
  C -->|"any blank fails"| B["Blocked:<br/>no commands"]
  C -->|"all pass"| Q["3. Quote and fill<br/>the blanks"]
  Q --> J["Commands in a fixed order:<br/>check, back up, fix, verify"]
  J --> S["4. The script runs them:<br/>dry run by default, live precheck,<br/>asks before any change"]
```

### Generating one finding's remediation

`GET /findings/{id}/remediation` runs `remediation.generator.generate`. Nothing is written to the database.

```mermaid
sequenceDiagram
  autonumber
  participant UI as Dashboard
  participant R as findings router
  participant F as FindingService
  participant DB as Database
  participant G as remediation.generator
  participant V as remediation.validators
  participant T as Template for the rule
  UI->>R: GET /api/v1/findings/42/remediation
  R->>F: get_remediation(42)
  F->>DB: SELECT finding WHERE id = 42
  break Finding not found
    F-->>R: NotFound, HTTP 404 error envelope
  end
  F->>G: generate(finding)
  G->>T: Look up the template in TEMPLATES by rule_id
  loop Each (kind, field) pair in template.checks, such as region and resource_id
    G->>V: validate(kind, value, field)
    V-->>G: None, or the field and the reason it fails
  end
  alt No template, an IP address where an allocation ID is needed, or a value fails its pattern
    G-->>F: RemediationOut with blocked = true, the reason, and no steps
  else All values valid
    G->>T: template.build(finding), which passes every value through shlex.quote
    T-->>G: precheck, backup, action, and verify steps, rollback text, notes
    G->>G: Number the steps, add the template's risk and reversible flag
    G-->>F: RemediationOut with blocked = false
  end
  F-->>R: RemediationOut
  R-->>UI: 200 JSON
  Note over G,T: Generated on each request. Never stored. Never run.
```

The safety checks between an untrusted identifier and a change in AWS:

```mermaid
flowchart LR
  IN["Identifier from an uploaded file or a scan (untrusted)"] --> P{"Matches the strict pattern for its type?"}
  P -->|no| BLK["blocked = true, no commands"]
  P -->|yes| Q["shlex.quote on every value"]
  Q --> TPL["Fixed template per rule: check, back up, act, verify"]
  TPL --> OUT["Commands returned as text"]
  OUT --> DRY["Script defaults to DRY_RUN=1"]
  DRY --> CONF["Engineer confirms each action"]
  CONF --> CRED["Runs with the engineer's own credentials"]
  CRED --> AWSX[("AWS")]
  RO["CCO instance role is read-only"] -.->|cannot change| AWSX
```

The patterns in `remediation/validators.py`:

| Identifier | Pattern |
|---|---|
| AWS region | `^[a-z]{2}(-gov)?-[a-z]+-\d$` |
| EBS volume | `^vol-[0-9a-f]{8}([0-9a-f]{9})?$` |
| EC2 instance | `^i-[0-9a-f]{8}([0-9a-f]{9})?$` |
| EBS snapshot | `^snap-[0-9a-f]{8}([0-9a-f]{9})?$` |
| Elastic IP allocation | `^eipalloc-[0-9a-f]{8}([0-9a-f]{9})?$` |
| NAT gateway | `^nat-[0-9a-f]{8}([0-9a-f]{9})?$` |
| Load balancer ARN | `^arn:aws(-[a-z]+)?:elasticloadbalancing:[a-z0-9-]+:\d{12}:loadbalancer/(app\|net)/[A-Za-z0-9-]{1,32}/[0-9a-f]{16}$` |
| Azure resource ID | A `/subscriptions/<GUID>/resourceGroups/<group>/providers/Microsoft.Compute` or `Microsoft.Network` path to a disk, snapshot, VM, or public IP |

Tests show that inputs such as `vol-1; rm -rf /`, `vol-$(whoami)`, a trailing newline, and `us-east-1 && curl x` are all blocked.

| Question | How CCO makes sure |
|---|---|
| Is it the right fix for this kind of waste? | Each rule has one recipe, written in advance. A snapshot test stores the exact output for each rule, so a recipe cannot change by accident. |
| Does it act on the right resource, and only that one? | The ID and Region come from AWS's own answer during a scan, or from the billing file, and must pass the pattern check. Each command names one resource. There are no wildcards. |
| Is the resource still waste when the script runs? | The precheck asks AWS again, live, just before the change. If the answer differs from what the rule found (for example, the volume is now `in-use`), the script skips that finding. |
| What if something fails halfway? | The order is fixed: back up, wait for the backup, fix, wait for AWS to confirm. Any failed command stops the script (`set -e`), so the fix never runs without a finished backup. |
| How do we know the script works? | Tests run it against a fake `aws` command and check the exact commands and their order in each case. The live demo ran it against real resources, and a new scan confirmed they were gone ([live-demo.md](live-demo.md)). |

### Building the plan script

`POST /remediation-plans` turns several findings into one bash script. A blocked finding becomes comment lines with the reason. The script uses six small helpers (`log`, `quoted`, `run`, `check`, `confirm`, `finished`), and each finding becomes one `if check <expect> <precheck> && confirm ...; then` block whose body runs the backup, action, and verify steps in order.

```mermaid
sequenceDiagram
  autonumber
  participant UI as Dashboard
  participant R as remediation-plans router
  participant F as FindingService
  participant DB as Database
  participant G as remediation.generator
  participant SB as remediation.script
  UI->>R: POST /api/v1/remediation-plans with finding_ids 1, 2, 3
  R->>F: plan(finding_ids, clock)
  F->>DB: SELECT finding WHERE id IN (1, 2, 3)
  break An ID does not exist
    F-->>R: unknown_findings with the missing IDs, HTTP 422
  end
  loop Each finding, in the order given
    F->>G: generate(finding)
    G-->>F: RemediationOut
  end
  F->>SB: render(findings with their remediations, generated_at)
  SB->>SB: Header with totals, set -euo pipefail, DRY_RUN default 1, the helpers
  loop Each remediation
    alt blocked
      SB->>SB: Write a comment that explains the skip
    else not blocked
      SB->>SB: Write "if check expect precheck && confirm", then run each backup, action, and verify step
    end
  end
  SB-->>F: Script text
  F-->>R: Script text
  R-->>UI: 200 text/x-shellscript with Content-Disposition attachment
```

At run time: a failed precheck skips that finding and moves on, a failed command stops the whole script, and a dry run calls nothing and needs no AWS credentials. [Section 12](#12-worked-example-one-unattached-volume-end-to-end) shows a complete script.

## 12. Worked example: one unattached volume, end to end

This section follows one resource from the first upload to realized savings. Every row, command, and output here is asserted by tests: `tests/test_worked_example.py` replays the whole story with moto, `tests/unit/test_templates.py` checks the remediation JSON, and `tests/unit/test_script.py` checks that the generator produces exactly the script below and that it behaves as shown against a fake `aws` command.

| Fact | Value |
|---|---|
| Account and Region | `111111111111` (an example) in `us-east-1`, so the numbers match the bundled price table |
| Resource | `vol-0a1b2c3d4e5f60718`, gp3, 100 GB, named `old-build-cache`. It has been unattached since the CI job that used it was removed. |
| Inputs | The November CUR 2.0 export, then a live scan |
| Rule | `AWS-EBS-UNATTACHED`: the volume state is `available` |

### Timeline

| Step | Time (UTC) | Event | Rows written | Finding 42 |
|---|---|---|---|---|
| 1 | 09:00 | Upload `aws_cur2_2026-11.csv.gz` | INSERT `ingestion` 1. INSERT 1,860 `cost_line_item` rows, 30 of them for this volume. INSERT `analysis_run` 1. | Not created yet. The rule needs inventory, and no volume is known yet. |
| 2 | 09:05 | Scan us-east-1 | INSERT `scan` 1, `resource` 311, `analysis_run` 2, `finding` 42 | `open` |
| 3 | 09:20 | Acknowledge | UPDATE `finding` 42 | `acknowledged` |
| 4 | 09:25 | Open the fix, download the script | Nothing. Remediation is generated for each request and never stored. | `acknowledged` |
| 5 | 09:30 | Run the script: dry run, then for real | Nothing in CCO. In AWS: a backup snapshot is created and the volume is deleted. | `acknowledged` |
| 6 | 09:45 | Scan us-east-1 again | INSERT `scan` 2. UPDATE `resource` 311 to gone. INSERT `resource` 312 (the backup snapshot). INSERT `analysis_run` 3. UPDATE `finding` 42. | `resolved`, reason `remediated` |

```mermaid
sequenceDiagram
  autonumber
  actor E as Engineer
  participant CCO as CCO API and services
  participant DB as Database
  participant AWS as AWS
  E->>CCO: Upload aws_cur2_2026-11.csv.gz
  CCO->>DB: INSERT ingestion 1, 1,860 cost_line_item rows, analysis_run 1
  Note over DB: No volume rows yet, so no EBS finding
  E->>CCO: Scan us-east-1
  CCO->>AWS: ec2 DescribeVolumes (read-only role)
  AWS-->>CCO: vol-0a1b2c3d4e5f60718, state available
  CCO->>DB: INSERT scan 1, resource 311, analysis_run 2, finding 42 (open, 8.00 USD, low)
  E->>CCO: Acknowledge finding 42
  CCO->>DB: UPDATE finding 42 (acknowledged)
  E->>CCO: Download the script for finding 42
  CCO-->>E: remediation-plan.sh (generated, not stored)
  E->>AWS: DRY_RUN=0 bash remediation-plan.sh with the engineer's own credentials
  AWS-->>E: Backup snapshot created, volume deleted
  E->>CCO: Scan us-east-1 again
  CCO->>AWS: ec2 DescribeVolumes
  AWS-->>CCO: The volume is not in the list
  CCO->>DB: INSERT scan 2, UPDATE resource 311 (gone), INSERT analysis_run 3, UPDATE finding 42 (resolved)
  CCO-->>E: Realized savings 8.00 USD per month
```

Finding 42 in the lifecycle:

```mermaid
stateDiagram-v2
  direction LR
  [*] --> open: run 2 - rule matched, new fingerprint
  open --> acknowledged: PATCH by the engineer
  acknowledged --> resolved: run 3 - volume gone, reason remediated
  resolved --> [*]
```

### Step 1: upload the billing export

The CSV line for 14 November (a real CUR 2.0 file has many more columns; the parser reads only the ones it maps):

```csv
line_item_usage_start_date,line_item_usage_end_date,line_item_usage_account_id,line_item_product_code,line_item_usage_type,line_item_resource_id,product_region_code,line_item_usage_amount,pricing_unit,line_item_unblended_cost,line_item_currency_code,line_item_line_item_type,resource_tags
2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,USE1-EBS:VolumeUsage.gp3,vol-0a1b2c3d4e5f60718,us-east-1,3.333333,GB-Mo,0.266667,USD,Usage,"{""user_team"":""ci""}"
```

`ingest.detect` picks `aws_cur2`. `ingest.parsers` maps each column, parses dates as UTC and numbers as `Decimal`, maps `Usage` to `usage`, and removes `user_` from tag keys. `ingest.keys` keeps the volume ID as the key; an ARN for the same volume would give the same key. The row becomes `cost_line_item` 1207. Analysis run 1 finds nothing for this volume, because `AWS-EBS-UNATTACHED` reads inventory and no volume is known yet.

### Step 2: scan the account

`scanners.aws` calls `ec2:DescribeVolumes`. The part of the response for this volume:

```json
{
  "VolumeId": "vol-0a1b2c3d4e5f60718",
  "Size": 100,
  "VolumeType": "gp3",
  "Iops": 3000,
  "State": "available",
  "Attachments": [],
  "AvailabilityZone": "us-east-1a",
  "CreateTime": "2026-03-02T10:00:00+00:00",
  "Tags": [{"Key": "Name", "Value": "old-build-cache"}, {"Key": "team", "Value": "ci"}]
}
```

ScanService upserts the record by (`aws`, `111111111111`, `vol-0a1b2c3d4e5f60718`), which gives `resource` 311. The scan also finds a second volume, `vol-0b2c3d4e5f6071829`, which is `in-use`. The scan then starts analysis run 2.

### Step 3: analysis run 2 creates finding 42

The cost index holds 8.000010 USD over 30 days for the volume. The rule checks `state == "available"`: true for `vol-0a1b2c3d4e5f60718`, false for the `in-use` volume. It returns one draft:

```python
FindingDraft(
    rule_id="AWS-EBS-UNATTACHED", provider="aws", account_id="111111111111", region="us-east-1",
    resource_key="vol-0a1b2c3d4e5f60718", resource_id="vol-0a1b2c3d4e5f60718",
    resource_type="ebs_volume", resource_name="old-build-cache",
    title="Unattached gp3 volume, 100 GB",
    category="unattached_storage", confidence="high",
    evidence=[Evidence("State", "available"), Evidence("Size", "100 GB"), Evidence("Volume type", "gp3")],
    recommended_action="Snapshot, then delete the volume",
    estimate_inputs={"volume_type": "gp3", "size_gb": 100},
)
```

| Check | Result |
|---|---|
| Fingerprint | `aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED` |
| Billing cost in the window | 8.000010 USD over 30 days covered |
| `monthly_cost` | 8.000010 x 30 / 30 = 8.000010, rounded half up to 8.00 |
| `cost_source` | `billing` (the list-price estimate, 0.08 x 100 = 8.00, is not used) |
| Severity | 8.00 is under 20, so `low` |
| Where it lands | No finding has this fingerprint, so finding 42 is inserted as `open` |

<details>
<summary><code>GET /api/v1/findings/42</code> after run 2</summary>

```json
{
  "id": 42,
  "fingerprint": "aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED",
  "rule_id": "AWS-EBS-UNATTACHED",
  "rule_title": "Unattached EBS volume",
  "category": "unattached_storage",
  "provider": "aws",
  "account_id": "111111111111",
  "region": "us-east-1",
  "resource_id": "vol-0a1b2c3d4e5f60718",
  "resource_type": "ebs_volume",
  "resource_name": "old-build-cache",
  "title": "Unattached gp3 volume, 100 GB",
  "status": "open",
  "status_reason": null,
  "severity": "low",
  "confidence": "high",
  "monthly_cost": "8.00",
  "cost_source": "billing",
  "evidence": [
    {"label": "State", "value": "available"},
    {"label": "Size", "value": "100 GB"},
    {"label": "Volume type", "value": "gp3"},
    {"label": "Cost basis", "value": "8.00 USD billed over 30 days"}
  ],
  "recommended_action": "Snapshot, then delete the volume",
  "first_seen_at": "2026-12-11T09:05:42Z",
  "last_seen_at": "2026-12-11T09:05:42Z",
  "resolved_at": null
}
```

</details>

### Step 4: acknowledge

```http
PATCH /api/v1/findings/42
Content-Type: application/json

{"status": "acknowledged", "reason": "CI team approved removal"}
```

`FindingService.set_status` updates the row. An acknowledged finding still counts in monthly waste. If an analysis runs now, the rule returns the same fingerprint, so the service keeps `acknowledged` and refreshes the cost, evidence, `last_seen_at`, and `last_run_id`.

### Step 5: generate the fix

`remediation.generator` checks `resource_id` against `^vol-[0-9a-f]{8}([0-9a-f]{9})?$` and `region` against `^[a-z]{2}(-gov)?-[a-z]+-\d$`. Both match. `shlex.quote` leaves them unchanged, because they contain only safe characters.

<details>
<summary>The complete <code>AWS-EBS-UNATTACHED</code> template and its registry entry</summary>

```python
# backend/app/remediation/templates/aws.py
def ebs_unattached(f: FindingRecord) -> Remediation:
    vol = quote(f.resource_id)   # validated as an EBS volume ID before this call
    region = quote(f.region)     # validated as an AWS region before this call
    backup_tags = quote(f"ResourceType=snapshot,Tags=[{{Key=cco:backup-of,Value={f.resource_id}}}]")
    backup_filter = quote(f"Name=tag:cco:backup-of,Values={f.resource_id}")
    return Remediation(
        steps=[
            Step("precheck", "Confirm the volume is still unattached",
                 cli=f"aws ec2 describe-volumes --region {region} --volume-ids {vol} "
                     f"--query {quote('Volumes[0].State')} --output text",
                 expect="available"),
            Step("backup", "Snapshot the volume so it can be restored",
                 cli=f"aws ec2 create-snapshot --region {region} --volume-id {vol} "
                     f"--description {quote('CCO backup before delete')} --tag-specifications {backup_tags}"),
            Step("backup", "Wait until the backup snapshot is complete",
                 cli=f"aws ec2 wait snapshot-completed --region {region} --owner-ids self --filters {backup_filter}"),
            Step("action", "Delete the volume",
                 cli=f"aws ec2 delete-volume --region {region} --volume-id {vol}",
                 cli_dry_run=f"aws ec2 delete-volume --region {region} --volume-id {vol} --dry-run",
                 sdk=boto3_ec2(f.region, f"ec2.delete_volume(VolumeId={f.resource_id!r}, DryRun=True)  # set DryRun=False to delete")),
            Step("verify", "Wait until AWS reports the volume as deleted",
                 cli=f"aws ec2 wait volume-deleted --region {region} --volume-ids {vol}"),
        ],
        rollback=(f"Find the backup snapshot: aws ec2 describe-snapshots --region {region} --owner-ids self "
                  f"--filters {backup_filter} --query {quote('Snapshots[0].SnapshotId')} --output text. "
                  f"Then create a volume from it: aws ec2 create-volume --region {region} "
                  f"--availability-zone <zone> --snapshot-id <snapshot-id>"),
        notes=["The backup snapshot costs 0.05 USD per GB-month for the data it holds. Delete it when you no longer need it."],
    )


# The registry entry: the only place the rule's risk, reversibility, and checks are declared.
REGION = ("aws_region", "region")
TEMPLATES = {
    "AWS-EBS-UNATTACHED": Template(
        ebs_unattached,
        "medium",                                  # risk
        False,                                     # reversible
        (REGION, ("ebs_volume", "resource_id")),   # (validator kind, finding field) pairs
        backup_kind="snapshot",
    ),
    # ... one entry per rule
}
```

</details>

<details>
<summary><code>GET /api/v1/findings/42/remediation</code>: the five steps</summary>

```json
{
  "finding_id": 42,
  "rule_id": "AWS-EBS-UNATTACHED",
  "risk": "medium",
  "reversible": false,
  "blocked": false,
  "blocked_reason": null,
  "steps": [
    {
      "order": 1,
      "kind": "precheck",
      "description": "Confirm the volume is still unattached",
      "cli": "aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text",
      "expect": "available",
      "cli_dry_run": null,
      "sdk": null
    },
    {
      "order": 2,
      "kind": "backup",
      "description": "Snapshot the volume so it can be restored",
      "cli": "aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'",
      "expect": null,
      "cli_dry_run": null,
      "sdk": null
    },
    {
      "order": 3,
      "kind": "backup",
      "description": "Wait until the backup snapshot is complete",
      "cli": "aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718",
      "expect": null,
      "cli_dry_run": null,
      "sdk": null
    },
    {
      "order": 4,
      "kind": "action",
      "description": "Delete the volume",
      "cli": "aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718",
      "expect": null,
      "cli_dry_run": "aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --dry-run",
      "sdk": "import boto3\nec2 = boto3.client('ec2', region_name='us-east-1')\nec2.delete_volume(VolumeId='vol-0a1b2c3d4e5f60718', DryRun=True)  # set DryRun=False to delete"
    },
    {
      "order": 5,
      "kind": "verify",
      "description": "Wait until AWS reports the volume as deleted",
      "cli": "aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718",
      "expect": null,
      "cli_dry_run": null,
      "sdk": null
    }
  ],
  "rollback": "Find the backup snapshot: aws ec2 describe-snapshots --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718 --query 'Snapshots[0].SnapshotId' --output text. Then create a volume from it: aws ec2 create-volume --region us-east-1 --availability-zone <zone> --snapshot-id <snapshot-id>",
  "notes": [
    "The backup snapshot costs 0.05 USD per GB-month for the data it holds. Delete it when you no longer need it."
  ]
}
```

</details>

Three design choices in this template: the backup snapshot carries the tag `cco:backup-of`, so the wait step and the rollback find it without capturing its ID; the delete waits until the snapshot is complete; and the verify step uses `wait volume-deleted`, which treats "not found" as success.

**When validation fails.** If a tampered upload had set the resource ID to `vol-0a1b2c3d; rm -rf /`, the pattern check fails and the generator returns no commands:

```json
{
  "finding_id": 42,
  "rule_id": "AWS-EBS-UNATTACHED",
  "risk": "medium",
  "reversible": false,
  "blocked": true,
  "blocked_reason": "resource_id does not match the EBS volume ID pattern",
  "steps": [],
  "rollback": null,
  "notes": []
}
```

Quoting is a second layer. Even without the pattern check, `shlex.quote` would turn that value into one argument, `'vol-0a1b2c3d; rm -rf /'`, so the shell would not run `rm`.

### Step 6: the plan script, and what happens when it runs

The engineer selects finding 42 and clicks "Download script". This is the real file the generator writes. Each `run` and `check` line holds a step's `cli` string unchanged.

<details open>
<summary><code>remediation-plan.sh</code> for finding 42</summary>

```bash
#!/usr/bin/env bash
# Generated by Cloud Cost Optimizer on 2026-12-11T09:25:00Z
# Findings: 1 | Estimated monthly savings: 8.00 USD
# Default is dry run: it prints the commands and changes nothing.
# Run with DRY_RUN=0 and your own AWS credentials to make changes. CCO never runs this script.
set -euo pipefail
DRY_RUN="${DRY_RUN:-1}"
export AWS_PAGER=""  # stop AWS CLI v2 from opening a pager mid-script
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
quoted() {  # print a command the way you would type it
  local safe='^[A-Za-z0-9_@%+=:,./-]+$' sq="'" esc="'\"'\"'" out="" a
  for a in "$@"; do
    if [[ "$a" =~ $safe ]]; then out+="$a "; else out+="'${a//$sq/$esc}' "; fi
  done
  printf '%s' "${out% }"
}
run() { log "+ $(quoted "$@")"; [[ "$DRY_RUN" != "0" ]] && return 0; "$@"; }
check() {
  local want="$1"; shift
  log "? $(quoted "$@")  (must print: $want)"
  [[ "$DRY_RUN" != "0" ]] && return 0
  local got
  got="$("$@" 2>&1)" || true
  [[ "$got" == "$want" ]] && return 0
  log "Precheck failed: expected '$want', got '$got'"
  return 1
}
confirm() { [[ "$DRY_RUN" != "0" ]] && return 0; local a; read -r -p "$1 [y/N] " a; [[ "$a" == "y" ]]; }
finished() { if [[ "$DRY_RUN" != "0" ]]; then log "$1: dry run, nothing changed"; else log "$1: applied"; fi; }

# Finding 42: AWS-EBS-UNATTACHED vol-0a1b2c3d4e5f60718 in us-east-1 (8.00 USD/month)
# Risk: medium. Reversible: only from the backup snapshot.
if check available aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text \
  && confirm 'Apply finding 42 (AWS-EBS-UNATTACHED, vol-0a1b2c3d4e5f60718)?'; then
  run aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
  run aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718
  run aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718
  run aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718
  finished 'Finding 42'
else
  log 'Finding 42: skipped'
fi
```

</details>

**Dry run (the default).** The script prints every command and calls nothing. It needs no AWS credentials.

```text
$ bash remediation-plan.sh
[09:30:02] ? aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text  (must print: available)
[09:30:02] + aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
[09:30:02] + aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718
[09:30:02] + aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718
[09:30:02] + aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718
[09:30:02] Finding 42: dry run, nothing changed
```

**Real run, with the engineer's own credentials.** The precheck runs first, then the script asks before changing anything. The `create-snapshot` output is shortened.

```text
$ DRY_RUN=0 AWS_PROFILE=ops bash remediation-plan.sh
[09:31:10] ? aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text  (must print: available)
Apply finding 42 (AWS-EBS-UNATTACHED, vol-0a1b2c3d4e5f60718)? [y/N] y
[09:31:14] + aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
{
    "SnapshotId": "snap-0e1f2a3b4c5d6e7f8",
    "VolumeId": "vol-0a1b2c3d4e5f60718",
    "State": "pending",
    "VolumeSize": 100
}
[09:31:15] + aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718
[09:34:00] + aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718
[09:34:01] + aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718
[09:34:17] Finding 42: applied
```

**When something is not as expected.** Each case below is a test against a fake `aws` command:

| Situation | What the script does | `aws` commands run |
|---|---|---|
| Dry run | Prints all five commands | None |
| Normal run, answer `y` | Precheck passes, then backup, wait, delete, verify | 5 |
| Engineer answers anything other than `y` | Logs `Finding 42: skipped` and goes on | 1 (the precheck) |
| Someone attached the volume after the scan | The precheck prints `in-use`, not `available`. The finding is skipped. | 1 |
| Someone already deleted the volume | The precheck prints an `InvalidVolume.NotFound` error. The finding is skipped. | 1 |
| `create-snapshot` fails, for example for lack of permission | `set -e` stops the script. The delete never runs. | 2 |
| The snapshot takes longer than the waiter allows (40 checks, 15 seconds apart) | The wait fails and the script stops before the delete | 3 |

<details>
<summary>Output of the precheck mismatch and the failed backup</summary>

```text
[09:31:10] ? aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text  (must print: available)
[09:31:11] Precheck failed: expected 'available', got 'in-use'
[09:31:11] Finding 42: skipped
```

```text
[09:31:14] + aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
An error occurred (UnauthorizedOperation) when calling the CreateSnapshot operation: You are not authorized to perform this operation.
$ echo $?
254
```

</details>

### Step 7: scan again, and finding 42 resolves

Scan 2 does not see the volume, so `resource` 311 becomes `gone = true`. It does see the backup snapshot, which becomes `resource` 312; it is younger than 90 days, so `AWS-SNAPSHOT-ORPHANED` ignores it for now. Analysis run 3 decides:

1. The context leaves out gone resources, so only the `in-use` volume remains, and the rule returns no draft for finding 42.
2. Finding 42 is `acknowledged` and was not produced, so it resolves.
3. Resource 311 is still in the database, marked `gone`, so the reason is `remediated`, not `data_removed`.

```json
{
  "resource": {"id": 311, "gone": true},
  "finding": {
    "id": 42,
    "status": "resolved",
    "status_reason": "remediated",
    "resolved_at": "2026-12-11T09:45:43Z",
    "last_run_id": 2
  },
  "analysis_run": {
    "id": 3,
    "trigger": "scan",
    "ingestion_id": null,
    "scan_id": 2,
    "status": "succeeded",
    "error": null,
    "findings_new": 0,
    "findings_resolved": 1,
    "findings_open": 11,
    "total_monthly_waste": "279.45",
    "realized_monthly_savings": "8.00"
  }
}
```

Waste drops from 287.45 to 279.45 USD a month, and realized savings rise from 0.00 to 8.00. `GET /api/v1/summary` now returns (breakdowns, top findings, and the last run left out):

```json
{
  "currency": "USD",
  "total_monthly_waste": "279.45",
  "annual_waste": "3353.40",
  "open_findings": 11,
  "resolved_findings": 1,
  "realized_monthly_savings": "8.00"
}
```

The November billing rows for the volume stay in `cost_line_item`, because they are a true record of past spend. If a later scan or upload lists the volume as `available` again, the same fingerprint comes back and finding 42 returns to `open`.

## 13. Deployment and teardown on AWS

CCO was deployed twice to the project's selected Region, `eu-north-1`: once for the live demo, which was then torn down, and again as the public evaluation instance. The project's service control policies block Regional resources in every other Region. The real runs are recorded in [live-demo.md](live-demo.md) and [teardown-report.md](teardown-report.md).

```mermaid
flowchart TB
  OP[Operator, or anyone<br/>with public_access] -->|HTTP 80<br/>Elastic IP DNS name| SG
  subgraph AWS[AWS eu-north-1, default VPC]
    SG[Security group<br/>port 80 from the operator /32<br/>or everyone, no SSH]
    subgraph EC2[EC2 t3.small, Ubuntu 24.04]
      APP[cco container<br/>FastAPI + dashboard]
      PG[postgres:16 container<br/>named volume]
    end
    ROLE[Instance role<br/>scanner read-only + SSM core]
  end
  SG --- EC2
  ROLE --- EC2
  APP -->|Describe*, GetMetricData| AWSAPI[AWS APIs]
  OP -.->|aws ssm start-session| EC2
```

Terraform creates seven resources, each taggable one tagged `project=cco`, and reads three data sources:

| Resource | Settings |
|---|---|
| `data.aws_ssm_parameter` | Ubuntu 24.04 AMI ID from the public Canonical SSM parameter |
| `data.aws_vpc` (default) and its subnets | No new network resources |
| `aws_security_group` | Ingress TCP 80 from `var.operator_cidr` (a /32), or from `0.0.0.0/0` when `var.public_access` is true. Egress all. No port 22. |
| `aws_iam_role`, `aws_iam_role_policy`, `aws_iam_role_policy_attachment`, `aws_iam_instance_profile` | Trust `ec2.amazonaws.com`. Inline policy from `policies/scanner-readonly.json`, plus `AmazonSSMManagedInstanceCore`. |
| `aws_instance` | `t3.small` with **unlimited CPU credits**: standard mode starts with no credits and throttled the first-boot image build to the 20% baseline; the surplus costs cents. **IMDSv2 required with hop limit 2**, so the app container can reach the instance role. 20 GB encrypted gp3 root volume, public IP. Terraform ignores later AMI releases, so a new Ubuntu image never replaces the running instance. |
| `aws_eip` | An Elastic IP on the instance, so the public DNS name in `app_url` survives a stop and start. |

The instance's `user_data` creates a 2 GB swap file, installs **`docker.io`, `docker-compose-v2`, and `docker-buildx`** from Ubuntu packages (Compose needs Buildx to build the image), clones the public repository, writes `.env` with a random PostgreSQL password, demo mode, and (only with `live_demo_thresholds`) the loosened demo thresholds, runs `docker compose up -d --build`, and loads the demo data. The app applies Alembic migrations when it starts.

Expected cost while deployed: about 0.03 USD per hour (t3.small, public IPv4, 20 GB gp3), paid from Free plan credits. The demo deployment existed for about 11 minutes. A second, public deployment for evaluators started on 2026-12-11 and runs until the evaluation ends, at about 0.70 USD a day. It loads the demo data at first boot.

### Deploy sequence

`scripts/deploy/deploy.sh` (also `make deploy`) runs Terraform with the operator's current IP as a /32, or open to everyone with `PUBLIC_ACCESS=1`, then waits for `/healthz`. The first boot takes about 5 minutes because the instance builds the image itself.

```mermaid
sequenceDiagram
  autonumber
  actor O as Operator
  participant DS as scripts/deploy/deploy.sh
  participant TF as Terraform (laptop)
  participant AWS as AWS eu-north-1
  participant EC2 as EC2 instance (cloud-init)
  participant GH as GitHub (public repo)
  O->>DS: Run (make deploy)
  DS->>DS: operator_cidr = current public IP /32, git_repo_url = origin, git_ref = main
  DS->>TF: terraform init, then terraform apply with aws_region, operator_cidr, git_repo_url, git_ref
  TF->>AWS: Read the SSM parameter for the Ubuntu 24.04 AMI, read the default VPC
  TF->>AWS: Create the IAM role, read-only inline policy, SSM core attachment, instance profile
  TF->>AWS: Create the security group (port 80 from operator_cidr, or everyone with public_access; no port 22)
  TF->>AWS: Run a t3.small instance (unlimited CPU credits, IMDSv2 required with hop limit 2, encrypted gp3, user_data)
  TF->>AWS: Allocate an Elastic IP and associate it with the instance
  AWS-->>TF: instance_id, the Elastic IP and its public DNS name
  TF-->>DS: app_url
  AWS->>EC2: Boot and run user_data
  EC2->>EC2: Create swap, install docker.io, docker-compose-v2, and docker-buildx
  EC2->>GH: git clone at git_ref
  EC2->>EC2: Write .env (random DB password, CCO_SCAN_REGIONS=eu-north-1, A4 thresholds if live_demo_thresholds)
  EC2->>EC2: docker compose up -d --build (postgres starts, the app runs alembic upgrade head)
  loop Every 10 seconds, up to 15 minutes (about 5 in practice)
    DS->>EC2: curl app_url/healthz
  end
  EC2-->>DS: status ok
  DS-->>O: Healthy, with the dashboard URL
```

**Redeploying.** `scripts/deploy/redeploy.sh` uses SSM Run Command to pull the newest commit and rebuild in place. In this AWS project, Run Command ends with `AccessDenied` for the operator's role (the project's managed policies), so redeploys here use `terraform apply -replace=aws_instance.app`, which builds a fresh instance from the current commit.

### Teardown sequence

`scripts/teardown.sh` deletes the demo waste and remediation backups by tag, then runs `terraform destroy`. It is deliberately not a make target. `scripts/verify_teardown.sh` (also `make verify-teardown`) then proves, read-only, that nothing is left. Both scripts were written before the first `terraform apply`.

```mermaid
sequenceDiagram
  autonumber
  actor O as Operator
  participant TD as scripts/teardown.sh
  participant TF as Terraform
  participant VT as scripts/verify_teardown.sh
  participant AWS as AWS (eu-north-1 and us-east-1)
  participant SET as AWS Settings
  O->>TD: Run (not a make target, so it never runs by accident)
  TD->>AWS: Release Elastic IPs and delete volumes tagged cco:demo=true
  TD->>AWS: Deregister AMIs tagged cco:backup-of, with their snapshots
  TD->>AWS: Delete snapshots tagged cco:demo=true or cco:backup-of
  TD->>TF: terraform destroy
  TF->>AWS: Release the Elastic IP, delete the instance, security group, role policy and attachment, instance profile, role
  O->>VT: Run (make verify-teardown, read-only)
  VT->>AWS: In eu-north-1 and us-east-1, describe instances, volumes, snapshots, AMIs, Elastic IPs, NAT gateways, load balancers, and security groups other than default
  VT->>AWS: List IAM roles and instance profiles named cco*
  AWS-->>VT: Empty lists in eu-north-1 and IAM. In us-east-1, access denied by the project's Region policy, which counts as clean.
  VT-->>O: CLEAN, exit 0, output saved to docs/teardown-report.md
  Note over VT,AWS: Exit 1 if anything is left. Exit 2 if any other error stops a check.
  O->>SET: Close the project, then close the management account
```

The verify script checks both `eu-north-1` and `us-east-1`. In `us-east-1`, every call is denied by the project's service control policy, so nothing can exist there; the script reports those denials as clean. Any other error, or any error in the selected Region, means a check did not run, and the script exits 2. It prints only AWS error codes, never messages, because messages name the account.

The real teardown on 2026-12-11 deleted one backup snapshot and the six Terraform resources, and the verify script printed `CLEAN`. See [teardown-report.md](teardown-report.md) for the full output.
