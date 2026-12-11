# Design: Cloud Cost Optimizer & Remediation Engine (CCO)

This document describes how CCO meets `01-requirements.md`. `03-tasks.md` cites its sections as `D` plus the section number, for example `D8.2`.

How to read this design:

| If you want to know | Read |
|---|---|
| What the system is made of | Section 1 (architecture) and section 5.2 (module map) |
| What each user does, step by step | Section 2 (user journeys, product view) |
| How a UI event reaches the database and comes back | Section 12 (the same journeys inside the system) |
| What one row of each table looks like | Section 6.4 |
| How an uploaded file becomes rows | Section 7.5 |
| How rules decide what is waste | Section 8.1 |
| How findings are created, kept, and resolved | Section 8.2 |
| How a finding gets its monthly cost | Section 8.4 |
| How remediation commands are generated safely | Sections 9.4 and 9.5 |
| One finding followed from upload to realized savings, with every row and command | Section 18 |
| How CCO is deployed and removed on AWS | Section 13 |

All diagrams use Mermaid, which GitHub renders.

## 1. Architecture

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

Request flow for a billing upload:

1. The dashboard sends the file to `POST /api/v1/ingestions`.
2. Ingestion detects the format, parses rows as a stream, and stores `CostLineItem` rows in batches.
3. The ingestion service starts an analysis run.
4. The rules engine loads the current inventory and per-resource billed cost, evaluates every enabled rule, and upserts findings by fingerprint.
5. The dashboard refreshes the summary and findings through the API.

## 2. User journeys (product view)

This section shows what each user does in the dashboard and what CCO does in response. It treats CCO as one box. Section 12 shows the same journeys inside the system: which REST endpoint each UI event calls, which modules run, and which database tables they write.

### 2.1 Journey map

| ID | Journey | Persona | Starts on | Outcome | Requirements |
|---|---|---|---|---|---|
| J1 | Explore with demo data | FinOps analyst, reviewer | Overview (empty) | The dashboard shows sample waste across AWS and Azure | R3.4, R4.3, R7.1, R7.8, R8.3 |
| J2 | Upload a billing export or inventory | FinOps analyst | Data Sources | Costs or resources are stored and waste is detected again | R1.1 to R1.12, R2.1, R3.4 |
| J3 | Scan a live AWS project | Platform engineer | Data Sources | The inventory is refreshed from AWS and findings are updated | R2.2 to R2.6, R3.4, R3.7 |
| J4 | Investigate a finding and copy the fix | Platform engineer | Findings | The engineer has checked commands for one resource | R5.1 to R5.6, R5.8, R7.2, R7.3 |
| J5 | Remove waste in bulk and confirm savings | Platform engineer | Findings | The engineer removes the resources, the findings resolve, and savings appear | R3.7, R4.3, R5.7, R5.9, R7.4 |
| J6 | Triage a finding | Platform engineer | Findings | The finding is acknowledged or suppressed and keeps that status across runs | R3.8, R3.9 |
| J7 | Track savings over time | Engineering manager | Overview, History | The manager sees monthly waste, realized savings, and the trend | R4.3, R7.1, R7.7 |

Each journey below has a table of steps and a sequence diagram. In the tables, "UI event" is what the user does, "Product task" is what CCO does, and "User sees" is the result on screen.

### 2.2 J1: Explore with demo data

A first-time user sees an empty dashboard. One click loads sample billing exports and inventories for AWS and Azure and fills every page.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Opens Overview | Reports that no data exists yet | Empty state with "Load demo data" |
| 2 | Clicks "Load demo data" | Loads the bundled sample files for AWS and Azure | A spinner on the button |
| 3 | None | Finds waste with every rule and prices each finding | None |
| 4 | None | Builds the summary | KPI cards, charts, and the 10 most expensive findings |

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

### 2.3 J2: Upload a billing export or inventory

The analyst uploads a file exported from AWS or Azure. CCO recognizes the format, stores the valid rows, reports the rejected rows, and detects waste again.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Opens Data Sources and drops a file | Checks the size and whether the same file was uploaded before | Upload progress |
| 2 | None | Recognizes the format from the header row or JSON keys | None |
| 3 | None | Reads and checks every row, and keeps samples of rejected rows | None |
| 4 | None | Stores the costs, then finds and prices waste again | Result card: rows stored, rows rejected, error samples |
| 5 | Opens Overview | Builds the summary | Updated KPIs and spend trend |
| Alt | None | The format is not recognized | Error card that lists the headers found |
| Alt | None | The same file was uploaded before | Notice with a link to the earlier upload |

An inventory JSON file follows the same journey. CCO stores resources instead of costs.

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

### 2.4 J3: Scan a live AWS project

The engineer starts a scan from the dashboard. CCO reads the AWS project with read-only calls, records what exists, and detects waste again. The dashboard polls until the scan finishes.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Chooses Regions and clicks "Start scan" | Queues the scan | Status: queued |
| 2 | None | Reads volumes, IP addresses, instances with CPU metrics, snapshots, images, load balancers, and NAT gateways | Status: running |
| 3 | None | Records the inventory and marks resources that no longer exist as gone | None |
| 4 | None | Finds and prices waste again | Status: succeeded, with the resource count and a link to Findings |
| Alt | None | Credentials are missing or a permission is denied | Status: failed, with the missing credential or permission named |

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

### 2.5 J4: Investigate a finding and copy the fix

The engineer narrows the findings list, opens one finding, reads the evidence and the cost, and copies a remediation command.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Filters by provider and minimum cost, sorts by cost | Returns one page of matching findings | Sorted table |
| 2 | Clicks a finding | Returns the finding and builds its remediation | Drawer with evidence, cost, and cost source |
| 3 | None | Checks every identifier and Region against strict patterns | None |
| 4 | Opens a remediation tab | Has built the steps: check, back up, act, verify | CLI, dry-run, and SDK tabs, risk and rollback |
| 5 | Clicks "Copy" | None (the browser copies the text) | "Copied" |
| Alt | None | An identifier fails its pattern | The drawer explains why no commands were generated |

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

### 2.6 J5: Remove waste in bulk and confirm savings

The engineer downloads one script for several findings, runs it from a terminal with their own credentials, and scans again. The findings resolve and realized savings go up. CCO never runs the commands.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Selects findings and clicks "Download script" | Builds one bash script that runs in dry-run mode by default | File download |
| 2 | Runs the script with `DRY_RUN=1` in a terminal | None | Each command printed, nothing changed |
| 3 | Runs the script with `DRY_RUN=0` and confirms each action | None (the engineer's credentials make the changes) | AWS responses in the terminal |
| 4 | Starts a new scan (journey J3) | Sees the resources are gone, marks their findings resolved | Findings show "resolved" |
| 5 | Opens Overview | Adds the resolved findings to realized savings | Realized savings KPI goes up |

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

### 2.7 J6: Triage a finding

The engineer marks a finding as acknowledged (will fix later) or suppressed (kept on purpose, with a reason). CCO keeps that status in later runs while the finding is still detected.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Clicks "Suppress" in the drawer | None | Dialog that asks for a reason |
| 2 | Enters a reason and confirms | Records the status and the reason | Row shows "suppressed". Monthly waste drops. |
| 3 | None (a later analysis runs) | Detects the finding again and keeps it suppressed | No change |
| 4 | Clicks "Reopen" (optional) | Sets the status back to open | Row shows "open". Monthly waste rises. |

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

### 2.8 J7: Track savings over time

The manager checks how much waste is open, how much has been removed, and how that changed across analysis runs.

| Step | UI event | Product task | User sees |
|---|---|---|---|
| 1 | Opens Overview | Builds the summary | Monthly waste, annual waste, realized savings, breakdowns |
| 2 | Opens History | Lists analysis runs | Runs table and a chart of open waste and realized savings per run |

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

## 3. Technology choices

| Area | Choice | Reason |
|---|---|---|
| Language | Python 3.12 | Required by the brief. Stable wheels for every dependency. |
| Package manager | `uv` | Fast installs and a lock file |
| Web framework | FastAPI + Pydantic v2 + pydantic-settings | Generates OpenAPI from typed models, which the API-first design needs |
| ORM and migrations | SQLAlchemy 2.0 (synchronous) + Alembic | One code path for SQLite and PostgreSQL |
| PostgreSQL driver | `psycopg` 3 | Current driver for SQLAlchemy 2 |
| AWS SDK | `boto3[crt]` | Live scanner. The `crt` extra lets botocore read `aws login` profiles. |
| Tests | `pytest`, `pytest-cov`, FastAPI `TestClient`, `moto` | `moto` fakes the AWS APIs that the scanner calls |
| Lint and format | `ruff` | One tool for both |
| Frontend | React 19 + TypeScript + Vite | Chosen by the human |
| Styling | Tailwind CSS v4 | No custom CSS framework to maintain |
| Data fetching | TanStack Query | Caching, polling for scan status, and loading states |
| Routing | React Router | Five pages |
| Charts | Recharts | React components for bar, pie, and line charts |
| API client | `openapi-typescript` + `openapi-fetch` | Types come from the backend's OpenAPI document |
| Frontend tests | Vitest + Testing Library | Runs with the Vite config |
| Container | One multi-stage Docker image | Stage 1 builds the dashboard. Stage 2 is the Python runtime that serves the API and the built files. |
| Infrastructure | Terraform with the AWS provider, local state | No state bucket to create and delete |
| Deck | Marp (Markdown) exported to PPTX and PDF | The brief accepts PPT or Markdown. Marp produces both. |

Use the latest stable version of each library at build time. Lock files pin the versions.

## 4. Repository layout

```
cloud-cost-optimizer/
├── CLAUDE.md                     # Rules for the AI agent in this repository
├── README.md
├── prompts.md                    # Audit log of every human prompt
├── Makefile                      # dev, test, lint, fmt, samples, gen-api, docker-up
├── .claude/
│   ├── settings.json             # UserPromptSubmit hook registration
│   └── hooks/
│       ├── log_prompt.py         # Appends each prompt to prompts.md, starts the timer
│       └── elapsed.py            # Prints "Elapsed Time: Xh Ym"
├── specs/                        # This spec
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py               # App factory, middleware, static files, SPA fallback
│   │   ├── config.py             # Settings from CCO_* environment variables
│   │   ├── db.py                 # Engine, session dependency
│   │   ├── models.py             # SQLAlchemy tables
│   │   ├── schemas.py            # Pydantic request and response models
│   │   ├── errors.py             # Error envelope and exception handlers
│   │   ├── api/v1/               # One router per resource (thin: validate, call service, return)
│   │   ├── services/             # ingestion.py, scans.py, analysis.py, findings.py, summary.py
│   │   ├── ingest/               # detect.py, columns.py, parsers.py, inventory.py, keys.py
│   │   ├── rules/                # base.py, registry.py, context.py, aws.py, azure.py
│   │   ├── pricing.py            # Bundled price table and estimators
│   │   ├── remediation/          # validators.py, templates_aws.py, templates_azure.py, script.py
│   │   ├── scanners/aws.py       # boto3 read-only scanner
│   │   └── demo.py               # Loads bundled samples
│   └── tests/
│       ├── unit/                 # Parsers, keys, rules, pricing, validators, templates
│       ├── api/                  # Endpoint tests with TestClient on a temporary SQLite file
│       ├── golden/               # Samples produce exactly EXPECTED_FINDINGS.md
│       └── scanner/              # moto tests
├── frontend/
│   ├── package.json
│   ├── vite.config.ts            # Proxies /api to localhost:8000 in development
│   └── src/
│       ├── api/schema.d.ts       # Generated from docs/openapi.json. Do not edit by hand.
│       ├── api/client.ts         # openapi-fetch client and TanStack Query hooks
│       ├── components/           # KpiCard, DataTable, CodeBlock, StatusBadge, EmptyState
│       ├── pages/                # Overview, Findings, DataSources, Rules, History
│       └── lib/format.ts         # Currency, date, and number formatting
├── samples/                      # Generated sample exports and EXPECTED_FINDINGS.md
├── scripts/
│   ├── generate_samples.py
│   ├── export_openapi.py
│   ├── screenshots.py            # Playwright captures of each dashboard page
│   ├── demo/seed_waste.sh        # Creates tagged demo waste in AWS
│   ├── teardown.sh
│   └── verify_teardown.sh
├── infra/terraform/              # main.tf, iam.tf, variables.tf, outputs.tf, user_data.sh.tftpl
│   └── policies/scanner-readonly.json
├── docs/
│   ├── openapi.json              # Exported contract, checked in CI
│   ├── architecture.md
│   ├── screenshots/
│   ├── teardown-report.md
│   └── deck/deck.md (+ deck.pptx, deck.pdf)
├── Dockerfile
├── docker-compose.yml
└── .github/workflows/ci.yml
```

## 5. Backend layers and module map

### 5.1 Layers

| Layer | Package | Does | Does not |
|---|---|---|---|
| API | `app/api/v1` | Parse requests, call a service, map results to schemas | Hold business logic or SQL |
| Services | `app/services`, `app/demo.py` | Use cases: ingest a file, run a scan, run an analysis, change a finding's status, build remediation, build a summary | Know about HTTP |
| Domain | `app/ingest`, `app/rules`, `app/pricing.py`, `app/remediation` | Pure functions on plain data classes | Touch the database or network |
| Persistence | `app/models.py`, `app/db.py` | Tables and sessions | Hold business rules |
| Adapters | `app/scanners` | Call AWS and return plain data classes | Write to the database directly |

Domain code takes and returns plain data classes, so unit tests need no database and no network.

### 5.2 Module map: from REST endpoint to database table

Two diagrams show the module structure. The first shows which code calls which. The second shows which service reads and writes which table.

**Call path.** Each REST router module calls one service. The `meta` router's `POST /demo/seed` calls `demo.seed`, which drives IngestionService and AnalysisService. Services call the pure domain modules and the AWS adapter. IngestionService and ScanService store resources through the shared `services.resources` helpers. Domain modules never call services. Routers run no domain logic; they only import constants such as `SOURCE_TYPES` and build `RuleThresholds` from settings.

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

**Data path (writes).** Only services touch the database. This diagram shows every write. SummaryService only reads. The table in section 5.3 lists the reads as well.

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

### 5.3 Which module writes which table

| Table | Written by | When | Read by |
|---|---|---|---|
| `ingestion` | IngestionService | Every upload that passes the size and duplicate checks, and `DELETE /ingestions/{id}` | IngestionService |
| `cost_line_item` | IngestionService | Billing uploads, in batches of 1,000 rows | AnalysisService (cost index), SummaryService (spend trend) |
| `resource` | IngestionService (inventory upload), ScanService (live scan), both through `services.resources` | Inventory upload, scan | AnalysisService (rule context, and the `remediated` or `data_removed` decision) |
| `scan` | ScanService | Scan queued, running, finished | ScanService |
| `analysis_run` | AnalysisService | Every analysis run | AnalysisService (`list_runs`), IngestionService (`analysis_run_id`), SummaryService |
| `finding` | AnalysisService (insert, update, resolve), FindingService (status change) | Analysis run, `PATCH /findings/{id}` | FindingService, SummaryService |

Remediation steps and scripts are computed on each request from the `finding` row. They are never stored and never run.

## 6. Data model

### 6.1 Tables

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

| Table | Columns |
|---|---|
| `ingestion` | `id`, `filename`, `source_type` (`aws_cur_legacy`, `aws_cur2`, `focus`, `azure_export`, `inventory`), `provider`, `sha256` (unique; an upload with `force=true` replaces the earlier ingestion, see section 7.5), `status` (`pending`, `completed`, `completed_with_errors`, `failed`), `rows_total`, `rows_ingested`, `rows_rejected`, `errors_sample` (JSON), `period_start`, `period_end`, `created_at` |
| `cost_line_item` | `id`, `ingestion_id` (FK, cascade delete), `provider`, `account_id`, `usage_start`, `usage_end`, `service`, `usage_type`, `resource_id` (raw), `resource_key` (normalized, indexed), `region`, `quantity`, `unit`, `cost` (Numeric 18,6), `currency`, `charge_type` (`usage`, `credit`, `refund`, `tax`, `other`), `tags` (JSON) |
| `resource` | `id`, `provider`, `account_id`, `resource_key` (normalized), `resource_id` (raw), `resource_type`, `region`, `name`, `state`, `attached_to`, `size_gb`, `created_at`, `attributes` (JSON), `metrics` (JSON), `tags` (JSON), `source` (`upload`, `scan`), `ingestion_id` (nullable FK), `scan_id` (nullable FK), `first_seen_at`, `last_seen_at`, `gone` (bool). Unique on (`provider`, `account_id`, `resource_key`). |
| `scan` | `id`, `provider`, `account_id`, `regions` (JSON), `status` (`queued`, `running`, `succeeded`, `failed`), `resources_found`, `error`, `started_at`, `finished_at` |
| `analysis_run` | `id`, `trigger` (`manual`, `ingestion`, `scan`, `demo`), `ingestion_id` (nullable FK, set null on delete), `scan_id` (nullable FK), `status` (`running`, `succeeded`, `failed`), `error`, `findings_new`, `findings_resolved`, `findings_open`, `total_monthly_waste`, `realized_monthly_savings`, `params` (JSON of thresholds), `started_at`, `finished_at` |
| `finding` | `id`, `fingerprint` (unique), `rule_id`, `category`, `provider`, `account_id`, `region`, `resource_key`, `resource_id`, `resource_type`, `resource_name`, `title`, `status` (`open`, `acknowledged`, `suppressed`, `resolved`), `status_reason`, `severity`, `confidence`, `monthly_cost` (Numeric 12,2), `cost_source` (`billing`, `estimate`, `unknown`), `evidence` (JSON list of `{label, value}`), `recommended_action`, `first_seen_at`, `last_seen_at`, `resolved_at`, `last_run_id` (FK) |

Indexes: `cost_line_item(resource_key)`, `cost_line_item(usage_start)`, `finding(status, monthly_cost)`, `finding(rule_id)`, `resource(resource_type, gone)`.

`IngestionOut.analysis_run_id` is the newest `analysis_run` whose `ingestion_id` is that ingestion. Section 6.4 shows one sample row of each table.

### 6.2 `CostLineItem` (normalized billing row)

```python
@dataclass(frozen=True)
class CostLineItem:
    provider: Literal["aws", "azure"]
    account_id: str
    usage_start: datetime        # UTC
    usage_end: datetime          # UTC
    service: str                 # e.g. "AmazonEC2", "Storage"
    usage_type: str              # e.g. "USE1-EBS:VolumeUsage.gp3"
    resource_id: str | None      # raw value from the file
    resource_key: str | None     # normalized, see section 7.3
    region: str | None
    quantity: Decimal
    unit: str | None
    cost: Decimal
    currency: str                # must be "USD" (R1.10)
    charge_type: Literal["usage", "credit", "refund", "tax", "other"]
    tags: dict[str, str]
```

### 6.3 CCO inventory JSON format (version 1.0)

```json
{
  "schema_version": "1.0",
  "provider": "aws",
  "account_id": "111111111111",
  "collected_at": "2026-12-01T00:00:00Z",
  "resources": [
    {
      "resource_id": "vol-0a1b2c3d4e5f60718",
      "resource_type": "ebs_volume",
      "region": "us-east-1",
      "name": "old-build-cache",
      "state": "available",
      "attached_to": null,
      "size_gb": 100,
      "created_at": "2026-03-02T10:00:00Z",
      "attributes": {"volume_type": "gp3"},
      "metrics": {},
      "tags": {"team": "ci"}
    }
  ]
}
```

`resource_type` values:

| Provider | Values |
|---|---|
| AWS | `ebs_volume`, `elastic_ip`, `ec2_instance`, `ebs_snapshot`, `ami`, `load_balancer`, `nat_gateway` |
| Azure | `azure_disk`, `azure_public_ip`, `azure_vm`, `azure_snapshot` |

Fields each rule reads:

| Resource type | `state` values | `attributes` | `metrics` |
|---|---|---|---|
| `ebs_volume` | `available`, `in-use` | `volume_type`, `iops` | none |
| `elastic_ip` | `associated`, `unassociated` | `allocation_id`, `public_ip`, `association_id` | none |
| `ec2_instance` | `running`, `stopped` | `instance_type`, `stopped_since`, `attached_volume_ids`, `kept_volume_ids` (attached with `DeleteOnTermination=false`) | `cpu_avg_pct`, `cpu_max_pct`, `network_bytes_per_day`, `metric_days` |
| `ebs_snapshot` | `completed` | `source_volume_id`, `used_by_ami_ids` | none |
| `ami` | `available` | `snapshot_ids` | none |
| `load_balancer` | `active` | `type` (`application`, `network`), `healthy_target_count`, `arn` | none |
| `nat_gateway` | `available` | `allocation_ids` | `bytes_processed_window` |
| `azure_disk` | `Attached`, `Unattached`, `Reserved` | `sku`, `resource_group` | none |
| `azure_public_ip` | `associated`, `unassociated` | `ip_configuration_id`, `sku` | none |
| `azure_vm` | `running`, `stopped`, `deallocated` | `vm_size`, `resource_group` | none |
| `azure_snapshot` | `Succeeded` | `source_disk_id` | none |

### 6.4 Sample records: one row from each table

The six rows below tell one story, and section 18 follows it step by step. The story is an unattached 100 GB gp3 volume named `old-build-cache`, in an example AWS account (`111111111111`) in us-east-1:

1. The November CUR 2.0 export is uploaded.
2. A live scan finds the volume.
3. Analysis run 2 creates finding 42.

The counts and totals in the `ingestion`, `scan`, and `analysis_run` rows assume a full sample account, so they are illustrative. T6.4 compares the other three rows exactly and the run totals as changes between runs.

Each row is shown as JSON, as it stands right after run 2:

* Keys are column names.
* Times are UTC.
* `Numeric` columns (money and quantities) are strings, so no precision is lost.
* JSON columns are nested JSON.

How the rows link. Solid lines are foreign keys. Dashed lines match on `resource_key` and are not foreign keys.

```mermaid
flowchart LR
  ING["ingestion 1<br/>aws_cur2_2026-11.csv.gz"] -->|ingestion_id| CLI["cost_line_item 1207<br/>1 of 30 daily rows for the volume"]
  SCAN["scan 1<br/>us-east-1"] -->|scan_id| RES["resource 311<br/>vol-0a1b2c3d4e5f60718"]
  SCAN -->|scan_id| RUN["analysis_run 2<br/>trigger scan"]
  RUN -->|last_run_id| FND["finding 42<br/>AWS-EBS-UNATTACHED, open"]
  CLI -.->|"resource_key gives the cost"| FND
  RES -.->|"resource_key gives the state"| FND
```

#### `ingestion`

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

Where the values come from:

* `source_type`: `ingest.detect` found `line_item_usage_type` in the header (section 7.2).
* `sha256`: the hash of the uploaded bytes, used for the duplicate check.
* `status`: `completed_with_errors` if some rows were rejected, `failed` if no row was valid.
* `errors_sample`: up to 50 entries like `{"row": 418, "reason": "currency must be USD, found EUR"}`.
* `period_start` and `period_end`: the earliest `usage_start` and the latest `usage_end` in the file.

#### `cost_line_item`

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

Where the values come from:

* This is 1 of the 30 daily rows for the volume, the one for 14 November. Section 18.2 shows the CSV line it came from.
* `service`: AWS bills EBS under `AmazonEC2`.
* `resource_id` is the value as written in the file. `resource_key` is the normalized key from `ingest.keys` (section 7.3). A plain volume ID stays the same.
* `quantity`: 100 GB for 24 of the month's 720 hours, in GB-months.
* `charge_type`: the file says `Usage`. Only `usage` rows count toward waste (section 7.1).
* `tags`: the file says `{"user_team": "ci"}`. The parser removes the `user_` prefix.

#### `scan`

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

Where the values come from:

* `account_id` comes from `sts:GetCallerIdentity`, and `regions` from the request body.
* `status` moves from `queued` to `running` to `succeeded` or `failed`.
* `error` names what is missing when a scan fails, for example `AccessDenied: ec2:DescribeVolumes in us-east-1. Add it to the CCO read-only policy.`

#### `resource`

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

Where the values come from:

* Built from the `ec2:DescribeVolumes` response in section 18.3. `resource_id` is `VolumeId`, `state` is `State`, `size_gb` is `Size`, `created_at` is `CreateTime`, and `attributes` come from `VolumeType` and `Iops`.
* `name` is the `Name` tag. `attached_to` would be `Attachments[0].InstanceId`, but that list is empty.
* `state: available` means no instance uses the volume. This is the value the rule checks.
* `source` is `upload` for inventory files. Those rows set `ingestion_id` instead of `scan_id`.
* `last_seen_at` is updated by every scan that sees the resource. `gone` becomes `true` when a later scan of this account and Region does not see it (R2.5).

#### `analysis_run`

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

Where the values come from:

* Scan 1 started this run (R3.4), so `scan_id` is set and `ingestion_id` is `null`.
* `findings_new`: findings this run inserted. Finding 42 is one of them.
* `findings_open` and `total_monthly_waste` cover findings that are `open` or `acknowledged` after the run.
* `realized_monthly_savings`: the total for findings resolved as `remediated`, measured at the end of the run.
* `params`: the thresholds in effect (section 8.3), so a run can be explained later.

#### `finding`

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

Where the values come from:

* `fingerprint` is `provider:account_id:resource_key:rule_id`. The same resource and rule always give the same fingerprint, so later runs update this row instead of adding a new one.
* The resource fields come from resource 311. `title`, `category`, `confidence`, and `recommended_action` come from the rule.
* `status: open`: a new fingerprint starts as `open` (section 8.2).
* `status_reason` holds the reason the engineer gives, or `remediated` or `data_removed` when the finding resolves.
* `monthly_cost`: 8.000010 USD billed over 30 days, times 30 / 30, rounded to cents (section 8.4). `cost_source` is `billing` because billing rows exist for the key. Under 20 USD, so `severity` is `low` (R4.5).
* `evidence`: the rule writes the first three items. Cost attribution adds `Cost basis`.
* `last_seen_at` and `last_run_id` are updated by every run that produces the fingerprint.

## 7. Ingestion

### 7.1 Column mapping

The parser matches header names without regard to case. Each normalized field has a list of aliases. Assumption A1 applies: verify these names against current provider documentation during T1.4.

| Field | AWS CUR legacy | AWS CUR 2.0 | FOCUS 1.x | Azure Cost Management export |
|---|---|---|---|---|
| `usage_start` | `lineItem/UsageStartDate` | `line_item_usage_start_date` | `ChargePeriodStart` | `Date` or `UsageDate` |
| `usage_end` | `lineItem/UsageEndDate` | `line_item_usage_end_date` | `ChargePeriodEnd` | `Date` plus 1 day |
| `account_id` | `lineItem/UsageAccountId` | `line_item_usage_account_id` | `SubAccountId` | `SubscriptionId` or `SubscriptionGuid` |
| `service` | `lineItem/ProductCode` | `line_item_product_code` | `ServiceName` | `MeterCategory` or `ConsumedService` |
| `usage_type` | `lineItem/UsageType` | `line_item_usage_type` | `x_UsageType` (AWS), otherwise `SkuPriceId` or `ChargeDescription` | `MeterSubCategory` + `/` + `MeterName` |
| `resource_id` | `lineItem/ResourceId` | `line_item_resource_id` | `ResourceId` | `ResourceId` or `InstanceId` |
| `region` | `product/region` or `product/regionCode` | `product_region_code` | `RegionId` | `ResourceLocation` |
| `quantity` | `lineItem/UsageAmount` | `line_item_usage_amount` | `ConsumedQuantity` | `Quantity` |
| `unit` | `pricing/unit` | `pricing_unit` | `ConsumedUnit` | `UnitOfMeasure` |
| `cost` | `lineItem/UnblendedCost` | `line_item_unblended_cost` | `BilledCost` | `CostInBillingCurrency`, `PreTaxCost`, or `Cost` |
| `currency` | `lineItem/CurrencyCode` | `line_item_currency_code` | `BillingCurrency` | `BillingCurrency`, `BillingCurrencyCode`, or `Currency` |
| `charge_type` | `lineItem/LineItemType` | `line_item_line_item_type` | `ChargeCategory` | `ChargeType` |
| `tags` | `resourceTags/user:*` columns | `resource_tags` (JSON map) | `Tags` (JSON) | `Tags` (JSON or `"k": "v"` pairs) |

Checked on 2026-12-10 (task T1.4) against the AWS CUR 2.0 data dictionary: the names above match. FOCUS 1.3 renames `ProviderName` to `ServiceProviderName`, so the parser accepts both. CUR also has `Fee` line items, which map to `other`.

Charge type mapping: `Credit` becomes `credit`. `Refund` becomes `refund`. `Tax` becomes `tax`. `Usage`, `DiscountedUsage`, and `SavingsPlanCoveredUsage` become `usage`. Everything else becomes `other`. Only `usage` rows count toward waste cost (R1.9).

Tag keys: the parser removes the `user:` prefix (legacy CUR `resourceTags/user:team`) and the `user_` prefix (CUR 2.0 `{"user_team": ...}`), so both give the key `team`.

### 7.2 Format detection

Check in this order. The first match wins.

1. JSON object with `schema_version` and `resources`: `inventory`.
2. Header contains `line_item_usage_type`: `aws_cur2`.
3. Header contains `lineItem/UsageType`: `aws_cur_legacy`.
4. Header contains `BilledCost` and `ChargePeriodStart`: `focus`. Provider comes from `ProviderName` (`AWS` or `Microsoft`).
5. Header contains `MeterCategory` and one of the Azure cost columns: `azure_export`.
6. Otherwise: HTTP 422 with code `unknown_format` and the list of headers that were found.

JSON billing files are either a list of objects or `{"items": [...]}`. The keys are the same as the CSV headers.

### 7.3 Resource keys

Billing files and inventories name the same resource in different ways. `ingest/keys.py` converts both to one `resource_key`:

| Input | `resource_key` |
|---|---|
| `vol-0abc...`, `i-0abc...`, `snap-0abc...`, `eipalloc-0abc...`, `nat-0abc...` | Unchanged |
| `arn:aws:ec2:us-east-1:111111111111:snapshot/snap-0abc` | `snap-0abc` (text after the last `/`) |
| `arn:aws:ec2:...:volume/vol-0abc` | `vol-0abc` |
| `arn:aws:elasticloadbalancing:...:loadbalancer/app/web/50dc6c495c0c9188` | The full ARN. Load balancer IDs are only unique as ARNs. |
| `54.12.0.10` (public IPv4) | `ip:54.12.0.10` |
| `/subscriptions/.../resourceGroups/RG/providers/Microsoft.Compute/disks/Disk1` | Lowercased full ID. Azure IDs are not case-sensitive. |

For Elastic IPs, the scanner stores both the allocation ID and `ip:<address>`. Cost attribution tries both keys (assumption A2).

### 7.4 Parsing

* Read the upload into a temporary file while counting bytes. Stop and return HTTP 413 when the count passes the limit.
* Open `.gz` files with `gzip.open`. Read CSV with `csv.DictReader` and JSON with `json.load`.
* Validate each row into `CostLineItem`. Parse dates as ISO 8601, `YYYY-MM-DD`, or `MM/DD/YYYY` (Azure exports). Parse decimals with `Decimal`.
* Insert in batches of 1,000 rows with `session.execute(insert(...), rows)`.
* Record `period_start` and `period_end` from the minimum and maximum usage dates.

### 7.5 Ingestion flow end to end

This sequence shows one billing upload from the router to the database. A `break` block ends the request with the HTTP status shown.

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

With `force=true`, the new upload replaces the earlier one in one transaction. If the new file has no valid rows, the transaction rolls back and the earlier ingestion stays. This keeps `sha256` unique.

After a billing ingestion succeeds, the service deletes earlier cost rows for the same provider and account inside the new file's period. The newest upload wins, so a re-delivered month, or the same costs in a second format, is never counted twice.

An inventory upload takes the same path with two differences: `ingest.inventory` parses the file, and the service upserts `resource` rows by (`provider`, `account_id`, `resource_key`) instead of inserting `cost_line_item` rows. The file is a full snapshot of each account it lists: uploaded resources of those accounts that it leaves out are marked `gone`, as a scan does. A rejected row still names a resource that exists, so it does not mark that resource `gone`. A file with no valid row, an empty `resources` list included, is rejected with 422 `no_valid_rows` (R1.6) and changes no resource.

`IngestionService.ingest` has an `auto_analyze` flag (default `true`). The demo seed sets it to `false` for each sample file and runs one analysis at the end.

## 8. Rules engine

### 8.1 Interfaces

```python
@dataclass(frozen=True)
class FindingDraft:
    rule_id: str
    provider: str
    account_id: str
    region: str | None
    resource_key: str
    resource_id: str
    resource_type: str
    resource_name: str | None
    title: str
    category: Literal["unattached_storage", "idle_compute", "unused_network", "stale_backup", "idle_load_balancer"]
    confidence: Literal["high", "medium", "low"]
    evidence: list[Evidence]           # Evidence(label: str, value: str)
    recommended_action: str
    estimate_inputs: dict[str, Any]    # e.g. {"volume_type": "gp3", "size_gb": 100}

class Rule(Protocol):
    id: str
    provider: str
    resource_type: str
    title: str
    description: str
    needs: Literal["inventory", "billing", "either"]
    category: Category
    confidence: Confidence
    recommended_action: str
    thresholds: tuple[str, ...]        # thresholds shown with this rule in GET /rules
    def evaluate(self, ctx: RuleContext) -> Iterable[FindingDraft]: ...

@dataclass
class RuleContext:
    resources_by_type: dict[str, list[ResourceRecord]]   # excludes gone=True
    known_keys: set[str]                                 # keys of all resource rows, including gone=True
    costs: CostIndex                                     # see section 8.4
    now: datetime                                        # injectable clock; tests pin it
    thresholds: RuleThresholds
    def resources(self, resource_type: str) -> list[ResourceRecord]: ...
```

Two helpers in `rules/base.py` build drafts so each rule states only what differs. `draft_from(rule, resource, title=..., evidence=..., estimate_inputs=...)` copies the rule's fixed fields and the resource's identity. `billing_draft(...)` does the same for a finding built from cost rows alone.

Rules compare ages as `timedelta` values, not whole days, so a snapshot 20 minutes old is older than a threshold of 0 days.

`registry.py` holds the list of rule instances. A rule is enabled unless `CCO_RULES_DISABLED` lists its ID.

#### How the engine evaluates rules

Rules are pure functions. Each rule reads the `RuleContext` and returns `FindingDraft` objects. Rules never touch the database, never compute cost, and never decide severity. The analysis service does those steps after all rules have run.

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
  LOOP -->|no rules left| PRICE["Cost attribution for each draft (section 8.4)"]
  PRICE --> SEV["Severity from monthly cost (R4.5)"]
  SEV --> UPSERT["Upsert findings by fingerprint (section 8.2)"]
```

#### Rule decision map

This map shows which resource type each rule reads and the condition that creates a finding. Billing-only rules work from cost rows alone, so they still produce findings when no inventory exists (R3.3). A billing branch skips any key (or Elastic IP alternate key) in `known_keys`, so the inventory decides whenever it knows the resource. This avoids duplicate findings and lets a released address resolve. `AWS-NAT-IDLE` has no inventory branch, so it reads billing for every NAT gateway and does not skip known keys.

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

#### Example rule

Every rule has this shape. The example is the complete `AWS-EBS-UNATTACHED` rule.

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

### 8.2 Analysis run

`services/analysis.py` runs in one transaction:

1. Create an `analysis_run` row with status `running`.
2. Build `RuleContext` from the database.
3. Evaluate every enabled rule and collect `FindingDraft` objects. If two rules produce the same fingerprint, keep the first one.
4. For each draft, compute `monthly_cost` and `cost_source` (section 8.4) and `severity` (R4.5). Append one evidence item labeled `Cost basis` that explains the number, for example `8.00 USD billed over 30 days` or `us-east-1 list price: 0.08 USD per GB-month x 100 GB`.
5. Upsert each draft by fingerprint. Every seen finding gets new cost, severity, evidence, `last_seen_at`, and `last_run_id`. The status changes like this:
   * New fingerprint: insert with status `open`.
   * Existing and `resolved`: set status to `open`, clear `resolved_at` and `status_reason`.
   * Existing and `open`, `acknowledged`, or `suppressed`: keep the status and `status_reason`.
6. Resolve findings that are `open`, `acknowledged`, or `suppressed` and did not appear in this run. Skip findings of disabled rules: they keep their status. Set `status=resolved` and `resolved_at=now`. Set `status_reason` to one of two values:
   * `remediated`: a `resource` row with the finding's provider, account, and `resource_key` still exists, marked `gone` or no longer matching the rule. Realized savings count only these findings.
   * `data_removed`: no `resource` row has the key. Its inventory was deleted, or the finding came from billing alone, so CCO cannot confirm a fix. These findings do not count as savings.
7. Store counts and totals on the run and set status to `succeeded`. `findings_open` and `total_monthly_waste` cover findings that are `open` or `acknowledged` after the run. `realized_monthly_savings` is the total for all findings resolved as `remediated` at that moment, the same number `GET /summary` would show. On error, roll back, then store the run with status `failed` and the error text in a separate transaction.

A process-level lock prevents two analysis runs at the same time. The app runs one Uvicorn worker, so a `threading.Lock` is enough.

#### Analysis run sequence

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

#### Finding lifecycle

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

#### Where a finding lands after a run

Every run applies these two decisions. The first covers fingerprints the rules produced in this run. The second covers active findings the rules did not produce.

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

Findings that are already `resolved` and not produced again stay as they are. Section 18 walks one finding through these decisions in three runs.

Which statuses count where:

| Status | Counts in monthly waste | Counts in realized savings |
|---|---|---|
| `open` | Yes | No |
| `acknowledged` | Yes | No |
| `suppressed` | No | No |
| `resolved` with `status_reason = remediated` | No | Yes |
| `resolved` with `status_reason = data_removed` | No | No |

### 8.3 Thresholds (environment variables)

| Variable | Default |
|---|---|
| `CCO_BILLING_WINDOW_DAYS` | 30 |
| `CCO_RULE_EC2_IDLE_CPU_AVG_PCT` | 5 |
| `CCO_RULE_EC2_IDLE_CPU_MAX_PCT` | 15 |
| `CCO_RULE_EC2_IDLE_LOOKBACK_DAYS` | 14 |
| `CCO_RULE_EC2_IDLE_MIN_DAYS` | 7 |
| `CCO_RULE_EC2_STOPPED_DAYS` | 30 |
| `CCO_RULE_SNAPSHOT_AGE_DAYS` | 90 |
| `CCO_RULE_ELB_IDLE_LCU_MAX` | 1 |
| `CCO_RULE_NAT_IDLE_GB_MAX` | 1 |
| `CCO_RULES_DISABLED` | empty |

CPU for `AWS-EC2-IDLE` comes from `GetMetricData` with period 3600 and statistic `Average` over the lookback. `cpu_avg_pct` is the mean of the hourly values, `cpu_max_pct` the largest, and `metric_days` the number of UTC days with data. An instance with no data gets no finding.

### 8.4 Cost attribution

1. Look up billed `usage` cost for the finding's `resource_key` (and its alternate key for Elastic IPs) within the billing window: the `CCO_BILLING_WINDOW_DAYS` days that end at the latest `usage_end` in that account's data, not at today's date. A row counts when it overlaps the window (its `usage_end` is after the window start), so a monthly row that started before the window still counts in full. `CostIndex` holds total cost, total quantity, first `usage_start`, and last `usage_end` per account, region, `resource_key`, and `usage_type`.
2. If cost exists, `monthly_cost = cost * 30 / days_covered`, where `days_covered` is the number of days from the first `usage_start` to the last `usage_end`, capped at the window. A monthly billing row counts as a month, not one day. `cost_source = "billing"`. Compute with `Decimal` and round the result to cents, half up.
3. Otherwise, call the estimator for the resource type with `estimate_inputs`. `cost_source = "estimate"`. If no estimator applies (for example, an unknown instance type), `monthly_cost = 0.00` and `cost_source = "unknown"`.
4. For `AWS-EC2-STOPPED`, the cost is that of the attached volumes not in `kept_volume_ids`, because a stopped instance has no compute charge and kept volumes survive termination. If inventory does not describe one of those volumes and billing has no rows for them, the cost is `unknown`, because a partial estimate would understate it.
5. The `Cost basis` evidence shows `days_covered` rounded to 0.1 days, or to 0.01 days under one day, so a 36-hour row reads `1.5 days`.

#### Cost attribution flow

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

#### Worked examples

| Finding | Data found | Calculation | `monthly_cost` | `cost_source` | Severity |
|---|---|---|---|---|---|
| gp2 volume, 500 GB | 30 days billed, 50.00 USD in total | 50.00 x 30 / 30 | 50.00 | billing | medium |
| Idle Elastic IP | 20 days billed, 2.40 USD in total | 2.40 x 30 / 20 | 3.60 | billing | low |
| Stopped instance with a 200 GB gp3 volume | The volume is billed for 30 days, 16.00 USD in total | 16.00 x 30 / 30 | 16.00 | billing | low |
| Idle `m5.xlarge` | No billing rows | 0.192 x 730 | 140.16 | estimate | high |
| Live demo gp3 volume, 1 GB | No billing rows | 0.08 x 1 | 0.08 | estimate | low |
| Idle `x2iedn.xlarge` | No billing rows, type not in the price table | None | 0.00 | unknown | low |

### 8.5 Bundled price table (`pricing.py`, us-east-1, USD)

| Item | Price |
|---|---|
| EBS gp3 | 0.08 per GB-month |
| EBS gp2 | 0.10 per GB-month |
| EBS io1 / io2 | 0.125 per GB-month (IOPS charges ignored) |
| EBS st1 | 0.045 per GB-month |
| EBS sc1 | 0.015 per GB-month |
| EBS snapshot (standard) | 0.05 per GB-month |
| Public IPv4 address | 0.005 per hour (3.65 per month at 730 hours) |
| NAT gateway | 0.045 per hour |
| Application or Network Load Balancer | 0.0225 per hour |
| EC2 on-demand Linux | A small table: `t3.micro` 0.0104, `t3.small` 0.0208, `t3.medium` 0.0416, `t3.large` 0.0832, `m5.large` 0.096, `m5.xlarge` 0.192, `c5.large` 0.085, `r5.large` 0.126 per hour. Unknown types return no estimate and the finding shows "cost unknown". |
| Azure managed disk | Standard HDD 0.05, Standard SSD 0.075, Premium SSD 0.135 per GB-month (approximate) |
| Azure public IP (Standard, static) | 0.005 per hour |
| Azure snapshot | 0.05 per GB-month |
| Azure VM | `Standard_B2s` 0.0416, `Standard_D2s_v5` 0.096, `Standard_D4s_v5` 0.192 per hour |

Monthly hours: 730. Every estimate is labeled "estimate (us-east-1 list price)" in the API and the dashboard. The live demo runs in eu-north-1, so its estimates are approximate (assumption A5).

## 9. Remediation generator

### How the commands are built, in plain words

CCO never makes up commands. It works like a form letter: fixed text with a few blanks, and each blank is filled only with a value that passed a check.

1. **One fixed recipe per rule.** Each of the 11 rules has one recipe, written once in code. The recipe lists the AWS CLI or Azure CLI commands that fix that kind of waste, in order. Every recipe has the same four parts: check, back up, fix, verify. The commands come from the AWS CLI and Azure CLI documentation, and T3.2 checks them against it. Nothing is generated at run time, and no AI writes commands.
2. **The recipe has blanks.** The only blanks are the values that name the resource: its ID and its Region. Some rules also have an allocation ID or an ARN. Everything else in the command is fixed text.
3. **Each blank is checked before it is filled.** The value must match the exact shape of its kind of ID (section 9.2). For example, a volume ID must be `vol-` followed by 8 or 17 hexadecimal characters. If any blank fails, CCO returns no commands at all.
4. **The blanks are filled.** Each value is shell-quoted, then inserted into the fixed text.

```mermaid
flowchart LR
  F["Finding 42<br/>rule AWS-EBS-UNATTACHED<br/>vol-0a1b2c3d4e5f60718<br/>us-east-1"] --> R["1. Pick the recipe<br/>for the rule"]
  R --> C["2. Check each blank<br/>against its ID pattern"]
  C -->|"any blank fails"| B["Blocked:<br/>no commands"]
  C -->|"all pass"| Q["3. Quote and fill<br/>the blanks"]
  Q --> J["Commands in a fixed order:<br/>check, back up, fix, verify"]
  J --> S["4. The script runs them:<br/>dry run by default, live precheck,<br/>asks before any change"]
```

Example: the fix step of `AWS-EBS-UNATTACHED`.

| | |
|---|---|
| Recipe line | `aws ec2 delete-volume --region {region} --volume-id {volume_id}` |
| Values from finding 42 | `region` is `us-east-1`. `volume_id` is `vol-0a1b2c3d4e5f60718`. Both came from AWS's own answer to the scan. |
| Checks | `us-east-1` matches the region pattern. `vol-0a1b2c3d4e5f60718` matches the volume ID pattern. |
| Result | `aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718` |

How CCO makes sure the commands do the right thing:

| Question | How CCO makes sure |
|---|---|
| Is it the right fix for this kind of waste? | Each rule has one recipe, written in advance from the CLI documentation. A snapshot test stores the exact output for each rule, so a recipe cannot change by accident. |
| Does it act on the right resource, and only that one? | The ID and Region come from AWS's answer during the scan, or from the billing file, and must pass the pattern check. Each command names that one resource. There are no wildcards and no "delete all". |
| Is the resource still waste when the script runs? | The precheck asks AWS again, live, just before the change. If the answer differs from what the rule found, for example the volume is now `in-use`, the script skips that finding. |
| What if something fails halfway? | The order is fixed: back up, wait until the backup is complete, fix, then wait until AWS confirms. Any failed command stops the script, so the fix never runs without a finished backup. |
| How do we know the script really works? | Tests run the script against a fake `aws` command and check the exact commands and their order in each case (section 18.7). The live demo (section 14) then runs it against real resources in eu-north-1, and a new scan confirms they are gone. |

Section 9.3 lists the recipe for every rule. Section 18.6 shows the complete code of one recipe, and section 18.7 shows the script it produces.

### 9.1 Output shape

`GET /api/v1/findings/42/remediation` returns this for finding 42, the unattached volume in sections 6.4 and 18. The template code that builds it is in section 18.6.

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

Step fields:

| Field | Meaning |
|---|---|
| `order` | Run the steps in this order |
| `kind` | `precheck`, `backup`, `action`, or `verify` |
| `cli` | The command, ready to copy. Every value in it was validated and shell-quoted (section 9.2). |
| `expect` | For a precheck, the exact output that means it is still safe to go on. The plan script compares it (section 9.4). `null` means the engineer reads the output. |
| `cli_dry_run` | For EC2 actions, the same command with `--dry-run`. AWS checks permissions and changes nothing. |
| `sdk` | For action steps, a boto3 snippet with `DryRun=True` (R5.3) |

Generated steps use `aws ... wait` commands where the AWS CLI has a waiter. Waiters make the script pause until AWS reports the backup is complete or the resource is gone. Each waiter checks every 15 seconds, up to 40 times, then fails. A failure stops the script.

### 9.2 Identifier patterns

| Identifier | Pattern |
|---|---|
| AWS region | `^[a-z]{2}(-gov)?-[a-z]+-\d$` |
| EBS volume | `^vol-[0-9a-f]{8}([0-9a-f]{9})?$` |
| EC2 instance | `^i-[0-9a-f]{8}([0-9a-f]{9})?$` |
| EBS snapshot | `^snap-[0-9a-f]{8}([0-9a-f]{9})?$` |
| Elastic IP allocation | `^eipalloc-[0-9a-f]{8}([0-9a-f]{9})?$` |
| Public IPv4 | Valid by `ipaddress.IPv4Address` and not private. Used only to recognize an Elastic IP finding keyed by its address, which is then blocked (assumption A2); no command takes an IP address. |
| NAT gateway | `^nat-[0-9a-f]{8}([0-9a-f]{9})?$` |
| Load balancer ARN | `^arn:aws(-[a-z]+)?:elasticloadbalancing:[a-z0-9-]+:\d{12}:loadbalancer/(app\|net)/[A-Za-z0-9-]{1,32}/[0-9a-f]{16}$` |
| Azure resource ID | `^/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[-\w.()]{1,90}/providers/Microsoft\.(Compute\|Network)/(disks\|snapshots\|virtualMachines\|publicIPAddresses)/[-\w.]{1,80}$` |

After validation, the generator passes every value through `shlex.quote` (R5.6). Tests must show that these inputs are blocked: `vol-1; rm -rf /`, `vol-$(whoami)`, `` vol-`id` ``, `vol-0a1b2c3d\n`, `us-east-1 && curl x`, and an Azure ID that contains `'`.

### 9.3 Templates per rule

Each rule has one template function in `remediation/templates/`. Section 18.6 shows the complete `AWS-EBS-UNATTACHED` template. In the table, "→ `x`" means the precheck uses `--query ... --output text` (AWS) or `--query ... -o tsv` (Azure) and must print exactly `x`. The plan script skips the finding when the output differs, because the resource changed after the scan.

| Rule | Precheck → expected output | Backup | Action | Verify | Risk | Reversible |
|---|---|---|---|---|---|---|
| `AWS-EBS-UNATTACHED` | `describe-volumes`, `Volumes[0].State` → `available` | `create-snapshot` tagged `cco:backup-of`, then `wait snapshot-completed` | `delete-volume` | `wait volume-deleted` | Medium | Only from the snapshot |
| `AWS-EIP-IDLE` | `describe-addresses --allocation-ids`, `Addresses[0].AssociationId` → `None`. Without an allocation ID (billing alone, keyed by IP), the remediation is blocked: "scan the account first". | None | `release-address --allocation-id` | `describe-addresses` filtered by allocation ID, `length(Addresses)` prints `0` | Low | No. The same IP cannot be reclaimed. |
| `AWS-EC2-IDLE` | `describe-instances`, `Reservations[0].Instances[0].State.Name` → `running`. The notes repeat the CPU numbers. | None | `stop-instances` (default). The notes list resizing as the alternative. | `wait instance-stopped` | Low | Yes (`start-instances`) |
| `AWS-EC2-STOPPED` | `describe-instances`, same query → `stopped` | `create-image --no-reboot` tagged `cco:backup-of`, then `wait image-available` | `terminate-instances`. The notes list kept volumes, which the next scan reports as unattached. | `wait instance-terminated` | High | Only from the AMI |
| `AWS-SNAPSHOT-ORPHANED` | `describe-images --owners self` filtered by the snapshot ID, `length(Images)` → `0` | None | `delete-snapshot` | `describe-snapshots` filtered by snapshot ID, `length(Snapshots)` prints `0` | Medium | No |
| `AWS-ELB-IDLE` | `elbv2 describe-target-groups --load-balancer-arn`. No expected value: the engineer reads the output. The notes give the scan's healthy target count. | None | `elbv2 delete-load-balancer` | `elbv2 wait load-balancers-deleted` | Medium | No. Recreate from infrastructure code. |
| `AWS-NAT-IDLE` | `describe-nat-gateways`, `NatGateways[0].State` → `available` | None | `delete-nat-gateway`. The notes say its Elastic IP stays, and the next scan reports it as `AWS-EIP-IDLE`. | `wait nat-gateway-deleted` | Medium | No |
| `AZ-DISK-UNATTACHED` | `az disk show`, `diskState` → `Unattached` | `az snapshot create -g <rg> -n cco-backup-<disk> --source <id>`, with the group and disk name taken from the validated ID (name cut to 80 characters) | `az disk delete --ids <id> --yes` | `az disk wait --ids <id> --deleted` | Medium | Only from the snapshot |
| `AZ-PIP-UNASSOCIATED` | `az network public-ip show`, `ipConfiguration.id` → empty output | None | `az network public-ip delete --ids <id>` | `az network public-ip wait --ids <id> --deleted` | Low | No |
| `AZ-VM-STOPPED-NOT-DEALLOCATED` | `az vm get-instance-view`, `instanceView.statuses[1].code` → `PowerState/stopped` | None | `az vm deallocate --ids <id>` | `az vm get-instance-view`, same query prints `PowerState/deallocated` | Low | Yes (`az vm start`) |
| `AZ-SNAPSHOT-OLD` | `az snapshot show`, `provisioningState` → `Succeeded` | None | `az snapshot delete --ids <id>` | `az snapshot wait --ids <id> --deleted` | Medium | No |

### 9.4 Remediation plan script (R5.7)

`POST /api/v1/remediation-plans` with `{"finding_ids": [42, 43]}` returns `text/x-shellscript`. `remediation.script` writes the file in this order:

1. A header with the generation time, the number of findings, the total estimated monthly savings, and how to run the script.
2. `set -euo pipefail`, `DRY_RUN="${DRY_RUN:-1}"` so the default is a dry run (only `0` runs for real), and `export AWS_PAGER=""` so AWS CLI v2 does not stop the script with a pager.
3. Six small helpers:
   * `log` prints a timestamped line.
   * `quoted` prints a command the way you would type it.
   * `run` prints a command and runs it only when `DRY_RUN=0`.
   * `check` runs a precheck and compares its output with the expected value. In a dry run it only prints the precheck.
   * `confirm` asks `y/N`. In a dry run it skips the question.
   * `finished` logs the result.
4. One block per finding, built from its steps (section 9.1):

   | Step | Script line |
   |---|---|
   | `precheck` with an `expect` value | `if check <expect> <cli> && confirm '<prompt>'; then` |
   | `precheck` without an `expect` value | `run <cli>` before the block, then `if confirm '<prompt>'; then` |
   | `backup`, `action`, `verify` | `run <cli>`, in order, inside the `if` |
   | End of the block | `finished` inside the `if`, and a `skipped` log line in the `else` |

5. A finding with `blocked=true` becomes comment lines with the reason:

   ```bash
   # Finding 43: AWS-EBS-UNATTACHED skipped.
   # Blocked: resource_id does not match the EBS volume ID pattern.
   ```

The builder writes each step's `cli` text unchanged. The text is already validated and quoted, so the script runs exactly the commands the dashboard shows.

What happens at run time:

* A failed precheck skips that finding, and the script moves on to the next one. For example, the volume was attached again after the scan.
* A failed command stops the whole script, because of `set -e`. If the backup fails, the action after it never runs.
* A dry run calls nothing and needs no AWS credentials.

Section 18.7 shows a complete generated script and its output for each case. A test runs `bash -n` on every generated script, and `shellcheck` when it is installed. Another test runs the script against a fake `aws` command on `PATH` (T3.4).

How the script is built:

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

### 9.5 Remediation generation flow

This sequence shows how one finding becomes remediation steps. The same generator feeds the plan script in section 9.4.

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
  IN["Identifier from an uploaded file or a scan (untrusted)"] --> P{"Matches the strict pattern for its type? (section 9.2)"}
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

## 10. API contract

All paths are under `/api/v1` unless shown otherwise.

| Method and path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /healthz` | Liveness. Not under `/api/v1`. | 200 `{"status": "ok"}` | none |
| `GET /readyz` | Database check (`SELECT 1`). Not under `/api/v1`. | 200 `{"status": "ready"}` | 503 |
| `GET /meta` | Version, supported formats, demo mode flag | 200 `MetaOut` | none |
| `POST /ingestions` | Multipart upload. Form fields: `file`, optional `source_type`, optional `force` (replaces an earlier upload of the same file). | 201 `IngestionOut` | 409, 413, 422 |
| `GET /ingestions` | List, newest first | 200 page of `IngestionOut` | none |
| `GET /ingestions/{id}` | One ingestion | 200 | 404 |
| `DELETE /ingestions/{id}` | Delete with its rows, then re-run analysis | 204 | 404 |
| `POST /scans/aws` | Body `{"regions": ["eu-north-1"]}` | 202 `ScanOut` | 422 |
| `GET /scans` and `GET /scans/{id}` | Scan status | 200 | 404 |
| `POST /analyses` | Run analysis now | 201 `AnalysisRunOut` | 409 if a run is in progress |
| `GET /analyses` | Run history | 200 page | none |
| `GET /findings` | Query: `provider`, `rule_id`, `status` (repeatable), `region`, `account_id`, `min_cost`, `q` (resource ID or name contains), `sort` (`monthly_cost`, `severity` (sorts by cost, R4.5), `first_seen_at`, `last_seen_at`, `rule_id`, `provider`, `region`, `status`, `resource_id`; `-` for descending), `page`, `page_size` | 200 page of `FindingOut` | 422 |
| `GET /findings/{id}` | One finding | 200 | 404 |
| `PATCH /findings/{id}` | Body `{"status": "acknowledged" \| "suppressed" \| "open", "reason": "..."}`. `reason` is required for `suppressed`. | 200 | 404, 422 |
| `GET /findings/{id}/remediation` | Steps from section 9.1 | 200 `RemediationOut` | 404 |
| `POST /remediation-plans` | Body `{"finding_ids": [...]}` | 200 `text/x-shellscript` with `Content-Disposition: attachment` | 422 |
| `GET /rules` | Rules with thresholds in effect and open finding counts | 200 `list[RuleOut]` | none |
| `GET /summary` | KPIs and breakdowns (R4.3) | 200 `SummaryOut` | none |
| `GET /costs/trend` | Query: `group_by=service`, `days=30` | 200 `CostTrendOut` | none |
| `POST /demo/seed` | Load samples and run analysis | 201 `AnalysisRunOut` | 404 when demo mode is off or a sample file is missing, 409 if another analysis is still running after 60 seconds |

Response models (fields):

* `FindingOut`: `id`, `fingerprint`, `rule_id`, `rule_title`, `category`, `provider`, `account_id`, `region`, `resource_id`, `resource_type`, `resource_name`, `title`, `status`, `status_reason`, `severity`, `confidence`, `monthly_cost`, `cost_source`, `evidence`, `recommended_action`, `first_seen_at`, `last_seen_at`, `resolved_at`.
* `SummaryOut`: `currency`, `total_monthly_waste`, `annual_waste`, `open_findings`, `resolved_findings`, `realized_monthly_savings`, `by_category`, `by_provider`, `by_region`, `by_account` (each a list of `{key, monthly_cost, count}`), `top_findings` (10 `FindingOut`), `last_analysis` (`AnalysisRunOut` or null). `total_monthly_waste` and `open_findings` count findings with status `open` or `acknowledged`. `realized_monthly_savings` sums findings resolved with `status_reason = remediated` (section 8.2).
* `IngestionOut`: `id`, `filename`, `source_type`, `provider`, `status`, `rows_total`, `rows_ingested`, `rows_rejected`, `errors_sample`, `period_start`, `period_end`, `sha256`, `created_at`, `analysis_run_id`.
* `ScanOut`: `id`, `provider`, `account_id`, `regions`, `status`, `resources_found`, `error`, `started_at`, `finished_at`.
* `AnalysisRunOut`: `id`, `trigger`, `ingestion_id`, `scan_id`, `status`, `error`, `findings_new`, `findings_resolved`, `findings_open`, `total_monthly_waste`, `realized_monthly_savings`, `started_at`, `finished_at`.
* `RuleOut`: `id`, `provider`, `resource_type`, `title`, `description`, `category`, `needs`, `confidence`, `thresholds`, `enabled`, `open_findings`.
* `CostTrendOut`: `group_by`, `points` (list of `{date, key, cost}`).
* `MetaOut`: `version`, `demo_mode`, `api_key_required`, `source_types` (the values `source_type` accepts on upload), `max_upload_mb`, `scan_regions` (regions the scan form offers). The dashboard reads it once at startup to show or hide "Load demo data" and to fill the upload and scan forms.

When `CCO_API_KEY` is set, every `/api/v1` operation returns 401 without a matching `X-API-Key` header. The key is compared in constant time. `/healthz`, `/readyz`, `/docs`, and `/openapi.json` stay open, and the OpenAPI document lists the header as a security scheme so `/docs` can send it. The dashboard does not send a key, so key mode is for API-only use. The demo deployment relies on its security group instead (section 13).

Money values are JSON strings with two decimal places (for example `"112.40"`), so no floating-point rounding reaches the client.

## 11. Dashboard

### 11.1 Layout

A left sidebar holds links to Overview, Findings, Data Sources, Rules, and History. A top bar shows the time of the last analysis and a "Run analysis" button. Content width is designed for 1280 px and wider screens.

### 11.2 Pages

| Page | Content | API calls |
|---|---|---|
| Overview | 4 KPI cards. Bar chart of waste by category. Donut chart of waste by provider, with a region toggle. Line chart of daily spend by service. Table of the 10 most expensive open findings, each linking to the finding. | `/summary`, `/costs/trend` |
| Findings | Filter bar; text filters apply on Enter or when the field loses focus, and at least one status stays checked. Sortable, paged table; the first cell of each row links to the finding, and a checkbox selects it. Changing a filter or the sort clears the selection, and "Clear selection" does so on request. A page number past the end offers the last page. Detail drawer (a native modal `<dialog>`; focus returns to the row link on close) with evidence, cost and cost source, a remediation tab per format (CLI, dry run, SDK) with copy buttons, risk and reversible badges, rollback text, and Acknowledge, Suppress (asks for a reason), and Reopen buttons. Where the clipboard is unavailable, Copy selects the command instead. "Download script" for selected rows. | `/findings`, `/findings/{id}`, `/findings/{id}/remediation`, `PATCH /findings/{id}`, `/remediation-plans`, `/summary` |
| Data Sources | Drop zone for files. Upload result card. On a failed upload, the error details: the columns found for an unknown format, inventory problems, or sample rows. Ingestion table with a delete action. AWS scan form (region multi-select) with status that polls every 2 seconds until the scan finishes, for at most 15 minutes. The button waits only for a scan started from the page; a scan started elsewhere shows its status, and a new scan queues behind it. "Load demo data" button when demo mode is on. | `/ingestions`, `/scans`, `/demo/seed`, `/meta` |
| Rules | Table of rules with thresholds and open counts. | `/rules` |
| History | Table of the latest 200 analysis runs, with the total when there are more. Line chart of open waste and realized savings per run. | `/analyses` |

Before any data exists, Overview, Findings, and History show the same empty state with "Load demo data" and a link to Data Sources (R7.8). Charts show at most 8 series in a fixed color order that passes a color-blindness check; smaller series add up to "Other". A page that fails to render shows its error inside the layout, so navigation keeps working.

### 11.3 Contract workflow

1. `make gen-api` runs `scripts/export_openapi.py`, which writes `docs/openapi.json` from the FastAPI app without starting a server.
2. It then runs `openapi-typescript docs/openapi.json -o frontend/src/api/schema.d.ts`. The generator lives in its own package, `frontend/tools/openapi-typescript`, with a lockfile that pins `openapi-typescript` 7.13.0 and TypeScript 5.9. It needs the TypeScript 5 compiler API, which TypeScript 7 (used by the dashboard) does not ship.
3. CI runs `make gen-api` and fails if `git diff --exit-code` shows a change.

### 11.4 Serving

In development, Vite runs on port 5173 and proxies `/api` to port 8000. In the Docker image, FastAPI serves `frontend/dist` as static files and returns `index.html` for any non-API path that has no matching file, so client-side routes work.

## 12. Solution sequences: how each journey runs

These are the journeys from section 2, shown inside the system. Each diagram follows the request from the UI event to the REST endpoint, through the service and domain modules, to the database tables it reads and writes, and back to the screen. Shared steps point to their detailed diagrams instead of repeating them:

| Shared step | Detailed diagram |
|---|---|
| Upload and parsing | Section 7.5 |
| Rule evaluation | Section 8.1 |
| Analysis run (upsert and resolve findings) | Section 8.2 |
| Cost attribution | Section 8.4 |
| Remediation generation | Section 9.5 |
| Plan script generation | Section 9.4 |

Participant names match the modules in section 5.2. The dashboard uses TanStack Query. After every write it invalidates the affected queries, so the pages refetch.

### 12.1 J1 solution: explore with demo data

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
  Note over AS,DB: Full analysis run: section 8.2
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

### 12.2 J2 solution: upload a billing export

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
  Note over API,DB: Step-by-step detail with every error branch: section 7.5
```

### 12.3 J3 solution: scan a live AWS project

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

### 12.4 J4 solution: investigate a finding and copy the fix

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
    Note over RG: Validate, quote, fill the template: section 9.5
    RG-->>FS: RemediationOut
    API-->>UI: 200 RemediationOut
  end
  UI-->>U: Drawer with evidence, cost source, remediation tabs
  U->>UI: Click "Copy"
  UI->>UI: navigator.clipboard.writeText(command)
  UI-->>U: "Copied"
```

### 12.5 J5 solution: remove waste in bulk and confirm savings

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
  Note over RS: Sections 9.5 and 9.4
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
  API->>SCAN: Scan and analysis (section 12.3)
  SCAN->>DB: UPDATE resource SET gone = true for the 3 deleted resources
  SCAN->>DB: UPDATE finding 7, 8, 9 SET status resolved, status_reason remediated
  SCAN->>DB: UPDATE analysis_run SET findings_resolved, realized_monthly_savings
  UI->>API: GET /summary and GET /findings
  API-->>UI: Findings resolved, realized_monthly_savings higher
  UI-->>U: Findings show "resolved", savings KPI goes up
```

### 12.6 J6 solution: triage a finding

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
  Note over AS,DB: Next analysis run (section 8.2)
  AS->>AS: Rules produce a draft with finding 42's fingerprint again
  AS->>DB: UPDATE cost, evidence, last_seen_at. Keep status suppressed.
  Note over AS,DB: If the resource disappears, the run sets status resolved
```

### 12.7 J7 solution: track savings over time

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

## 13. Deployment on AWS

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

Terraform uses `var.aws_region` (default `eu-north-1`, the project's selected Region). The project blocks Regional resources in other Regions.

Terraform resources (all tagged `project=cco`):

| Resource | Settings |
|---|---|
| `data.aws_ssm_parameter` | Ubuntu 24.04 AMI ID from `/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id` |
| `data.aws_vpc` (default) and its subnets | No new network resources |
| `aws_security_group` | Ingress TCP 80 from `var.operator_cidr`, or from `0.0.0.0/0` when `var.public_access` is true (the evaluation instance). Egress all. No port 22. |
| `aws_iam_role` + `aws_iam_instance_profile` | Trust `ec2.amazonaws.com`. Attach `AmazonSSMManagedInstanceCore` and an inline policy from `policies/scanner-readonly.json`. |
| `aws_instance` | `t3.small` with unlimited CPU credits (standard mode starts with no credits and would throttle the first-boot build to the 20% baseline; the surplus costs cents), IMDSv2 required (`http_tokens = "required"`, hop limit 2 so the app container can reach the instance role), 20 GB gp3 root volume encrypted, public IP, `user_data` from the template. Terraform ignores later AMI releases, so a new Ubuntu image never replaces the running instance. |
| `aws_eip` | Associated with the instance, so the public DNS name in `app_url` survives a stop and start. It costs the same 0.005 USD per hour as the public IPv4 address it replaces. |

Scanner policy actions: `ec2:DescribeVolumes`, `ec2:DescribeAddresses`, `ec2:DescribeInstances`, `ec2:DescribeSnapshots`, `ec2:DescribeImages`, `ec2:DescribeNatGateways`, `elasticloadbalancing:DescribeLoadBalancers`, `elasticloadbalancing:DescribeTargetGroups`, `elasticloadbalancing:DescribeTargetHealth`, `cloudwatch:GetMetricData`, `sts:GetCallerIdentity`.

`user_data` steps:

1. Create a 2 GB swap file.
2. Install Docker Engine with the Compose and Buildx plugins from Ubuntu packages (`docker.io`, `docker-compose-v2`, `docker-buildx`). Compose needs Buildx to build the image.
3. Clone the public GitHub repository at `var.git_ref`.
4. Write `.env` with a random PostgreSQL password from `openssl rand -hex 24`, `CCO_DEMO_MODE=true`, `CCO_SCAN_REGIONS=eu-north-1`, and, when `var.live_demo_thresholds` is true (`LIVE_DEMO_THRESHOLDS=1` for `deploy.sh`), the loosened thresholds of assumption A4. The live demo needs them; the evaluation instance keeps the defaults.
5. Run `docker compose up -d --build`.
6. Wait for `/readyz`, then `POST /api/v1/demo/seed`, so the first visitor sees findings. If it fails, the dashboard starts empty and its Load demo data button does the same.

`scripts/deploy/deploy.sh` runs `terraform init` and `terraform apply` with the operator's current IP as a /32, then waits for `/healthz`. With `PUBLIC_ACCESS=1` it sets `public_access=true` instead. The AWS provider reads the `cco` login profile directly. The instance builds the image itself, so no container registry is needed. To redeploy, run `scripts/deploy/redeploy.sh`, which uses `aws ssm send-command` to fetch the newest commit and rebuild. Alternatively, run `terraform apply -replace=aws_instance.app`. In this AWS project, Run Command returns `AccessDenied` for the operator's role (the project's managed policies), so the `-replace` path is the one that works here.

Outputs: `app_url` (`http://` and the Elastic IP's public DNS name), `instance_id`, `public_ip` (the Elastic IP).

**Public evaluation instance.** Evaluators open the hosted URL, so on 2026-12-11 the human chose (prompt 12) to open port 80 to everyone and keep the live scan on. Anyone with the URL can then upload files (50 MB limit), load demo data, change finding statuses, and start a live scan. The scan uses the read-only instance role, so it can change nothing, but it shows the hosting project's account ID and resource list. CCO never runs remediation commands. The instance stays up until the evaluation ends, then runbook section 8 tears it down.

Expected cost (us-east-1 list prices, eu-north-1 is similar): t3.small about 0.021 USD per hour, public IPv4 0.005 per hour, 20 GB gp3 about 0.002 per hour. Total about 0.03 USD per hour, paid from Free plan credits.


### 13.1 Deploy sequence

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
  AWS-->>TF: instance_id, public_ip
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

### 13.2 Teardown sequence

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
  TF->>AWS: Delete the instance, security group, role policy and attachment, instance profile, role
  O->>VT: Run (make verify-teardown, read-only)
  VT->>AWS: In eu-north-1 and us-east-1, describe instances, volumes, snapshots, AMIs, Elastic IPs, NAT gateways, load balancers, and security groups other than default
  VT->>AWS: List IAM roles and instance profiles named cco*
  AWS-->>VT: Empty lists in eu-north-1 and IAM. In us-east-1, access denied by the project's Region policy, which counts as clean.
  VT-->>O: CLEAN, exit 0, output saved to docs/teardown-report.md
  Note over VT,AWS: Exit 1 if anything is left. Exit 2 if any other error stops a check.
  O->>SET: Close the project, then close the management account
```

## 14. Live demo design

`scripts/demo/seed_waste.sh` creates these resources in eu-north-1, each tagged `project=cco` and `cco:demo=true`:

| Resource | Cost while it exists | Expected rule |
|---|---|---|
| 1 GB gp3 volume, never attached | about 0.0001 USD per hour | `AWS-EBS-UNATTACHED` |
| 1 Elastic IP, never associated | 0.005 USD per hour | `AWS-EIP-IDLE` |
| Snapshot of a temporary 1 GB volume, then the volume is deleted | under 0.0001 USD per hour | `AWS-SNAPSHOT-ORPHANED` (with `CCO_RULE_SNAPSHOT_AGE_DAYS=0` on the instance) |
| The CCO instance itself | Already running | `AWS-EC2-IDLE`, with the A4 demo thresholds (deploy with `LIVE_DEMO_THRESHOLDS=1`; A4 loosens the CPU limits because the first boot builds the image) |

Demo sequence:

The demo follows journeys J3 and J5. Sections 12.3 and 12.5 show the internal flow.

Run the live demo before loading the sample data on the deployed instance, so that the KPIs show only the real account. If sample data is already loaded, delete those ingestions first.

1. Run a live scan from the deployed dashboard. Four findings appear with estimated costs.
2. Select the three demo waste findings. Download the remediation script.
3. Run it with `DRY_RUN=1`. Then the operator runs it with `DRY_RUN=0` in their own terminal, with their own credentials, and answers `y` at each prompt. The prompts need a keyboard, so an agent's shell would skip every finding. The instance role cannot change anything. In the 2026-12-11 run, the human approved in chat (prompt 7) that the agent pipe `y` into the prompts for the three tagged demo resources; `docs/live-demo.md` records it.
4. Run the scan again. The three findings change to `resolved`. Realized savings increase. One new low-cost finding appears: the backup snapshot the script took before deleting the volume. It matches `AWS-SNAPSHOT-ORPHANED` because the demo sets the age threshold to 0. This is expected, and `scripts/teardown.sh` deletes every snapshot tagged `cco:backup-of`.
5. Capture screenshots at steps 1, 3, and 4 for the deck.

## 15. Test strategy

| Level | What | Tooling |
|---|---|---|
| Unit | Each parser against each sample format, including malformed rows. Key normalization. Each rule with positive and negative cases. Pricing. Validators with the injection cases from section 9.2. Each template. | pytest |
| API | Every endpoint: success, validation errors, 404, 409, 413, pagination, sorting, filters, lifecycle transitions across two analysis runs | pytest + TestClient on a temporary SQLite file |
| PostgreSQL | The whole backend suite again, with `CCO_TEST_DATABASE_URL` pointing at a PostgreSQL 16 server. Each test gets its own database, copied from one migrated template. Text sort columns use `COLLATE "C"` on PostgreSQL, so both databases return the same order. | pytest + `postgres:16` service container in CI |
| Golden | `POST /demo/seed` produces exactly the findings in `samples/EXPECTED_FINDINGS.md`, with the clock pinned to 2026-12-11T09:00:00Z | pytest |
| Scanner | Create resources in moto, run the scanner, assert the inventory records | pytest + moto |
| Script | Generated script passes `bash -n` (and `shellcheck` when installed). With a fake `aws` on `PATH`: a dry run calls nothing, a precheck mismatch skips the finding, and a failing backup stops the script before the action (section 18.7). | pytest + subprocess |
| Worked example | Section 18 replayed as one test: create the volume in moto, upload a CUR 2.0 fixture, scan, acknowledge, check the remediation and script, delete the volume in moto, scan again. The `cost_line_item`, `resource`, and `finding` rows are compared with section 6.4 after replacing generated IDs and times. Run totals are compared as changes. | pytest + moto |
| Frontend | Formatters, findings filter state, remediation tabs and copy button | Vitest + Testing Library |
| Contract | Committed OpenAPI and TypeScript types match the app | CI step |
| Smoke | `docker compose up`, then `curl /healthz`, `POST /demo/seed`, `GET /summary` | Makefile target, run before deploy |

## 16. Sample dataset (`scripts/generate_samples.py`, seed 42)

Billing period: the 30 days ending on 2026-11-30. All files describe the same resources, so billing and inventory match by resource key.

AWS account `111111111111` (us-east-1 and eu-west-1):

| Count | Resource | Purpose |
|---|---|---|
| 3 | Unattached EBS volumes: gp3 100 GB, gp2 500 GB, io1 50 GB | `AWS-EBS-UNATTACHED` |
| 2 | Elastic IPs with `IdleAddress` billing and no association | `AWS-EIP-IDLE` |
| 1 | Elastic IP with `IdleAddress` billing only, not in inventory | `AWS-EIP-IDLE` through billing alone (R3.3) |
| 1 | Running `m5.xlarge` with CPU average 1.2% and maximum 6% over 14 days | `AWS-EC2-IDLE` |
| 1 | Instance stopped 45 days ago with a 200 GB gp3 volume attached | `AWS-EC2-STOPPED` |
| 4 | Snapshots older than 120 days whose source volumes no longer exist | `AWS-SNAPSHOT-ORPHANED` |
| 1 | ALB with 0 healthy targets | `AWS-ELB-IDLE` |
| 1 | NAT gateway with 0.2 GB processed | `AWS-NAT-IDLE` |
| Decoys | 5 busy instances, 6 attached volumes, 1 associated Elastic IP, 3 recent snapshots, 2 snapshots used by an AMI, 1 active ALB | Must produce no findings |

Azure subscription `00000000-0000-0000-0000-000000000001` (eastus):

| Count | Resource | Purpose |
|---|---|---|
| 2 | Unattached managed disks | `AZ-DISK-UNATTACHED` |
| 1 | Unassociated public IP | `AZ-PIP-UNASSOCIATED` |
| 1 | VM stopped but not deallocated | `AZ-VM-STOPPED-NOT-DEALLOCATED` |
| 1 | Snapshot 150 days old whose source disk no longer exists | `AZ-SNAPSHOT-OLD` |
| Decoys | 3 running VMs, 3 attached disks, 1 associated public IP | Must produce no findings |

Files written to `samples/`: `aws_cur2_2026-11.csv.gz`, `aws_cur_legacy_2026-11.csv`, `aws_focus_2026-11.csv`, `aws_inventory.json`, `azure_cost_export_2026-11.csv`, `azure_focus_2026-11.json`, `azure_inventory.json`, and `EXPECTED_FINDINGS.md`. The demo seed loads one billing file per provider plus both inventories. The other formats exist for parser tests.

## 17. Configuration summary

| Variable | Default | Purpose |
|---|---|---|
| `CCO_DATABASE_URL` | `sqlite:///./cco.db` | Database connection |
| `CCO_DEMO_MODE` | `false` | Enables `/demo/seed` |
| `CCO_API_KEY` | empty | Enables API key check (R6.5) |
| `CCO_CORS_ORIGINS` | `http://localhost:5173` | Allowed origins in development |
| `CCO_MAX_UPLOAD_MB` | 50 | Upload limit |
| `CCO_MAX_UNCOMPRESSED_MB` | 1024 | Largest size a gzip upload may unpack to |
| `CCO_SCAN_REGIONS` | `eu-north-1` | Default regions for live scans |
| `CCO_LOG_LEVEL` | `INFO` | Log level |
| `CCO_STATIC_DIR` | `<repository>/frontend/dist` | Built dashboard location. Without an `index.html` there, the app serves the API only. |
| Rule thresholds | Section 8.3 | |

## 18. Worked example: one unattached volume, end to end

This section follows one resource through CCO, from the first upload to realized savings. It shows:

* the input data
* how the rule decides
* how the finding is built and priced
* where it lands in the lifecycle
* the exact commands CCO generates, and what happens when they run
* how the finding resolves

Section 6.4 shows the full database rows.

| Fact | Value |
|---|---|
| Account and Region | `111111111111` (an example) in `us-east-1`, so the numbers match the bundled price table |
| Resource | `vol-0a1b2c3d4e5f60718`, gp3, 100 GB, named `old-build-cache`. It has been unattached since the CI job that used it was removed. |
| Inputs | The November CUR 2.0 export, then a live scan |
| Rule | `AWS-EBS-UNATTACHED`: the volume state is `available` |

The live demo (section 14) follows the same path in eu-north-1, with a 1 GB volume and an estimated cost.

### 18.1 Timeline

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

Finding 42 in the lifecycle (section 8.2):

```mermaid
stateDiagram-v2
  direction LR
  [*] --> open: run 2 - rule matched, new fingerprint
  open --> acknowledged: PATCH by the engineer
  acknowledged --> resolved: run 3 - volume gone, reason remediated
  resolved --> [*]
```

### 18.2 Step 1: upload the billing export

The CSV line for 14 November. A real CUR 2.0 file has many more columns. The parser reads only the ones in section 7.1.

```csv
line_item_usage_start_date,line_item_usage_end_date,line_item_usage_account_id,line_item_product_code,line_item_usage_type,line_item_resource_id,product_region_code,line_item_usage_amount,pricing_unit,line_item_unblended_cost,line_item_currency_code,line_item_line_item_type,resource_tags
2026-11-14T00:00:00Z,2026-11-15T00:00:00Z,111111111111,AmazonEC2,USE1-EBS:VolumeUsage.gp3,vol-0a1b2c3d4e5f60718,us-east-1,3.333333,GB-Mo,0.266667,USD,Usage,"{""user_team"":""ci""}"
```

1. `ingest.detect` finds `line_item_usage_type` in the header and picks `aws_cur2` (section 7.2).
2. `ingest.parsers` maps each column (section 7.1). It parses the dates as UTC and the numbers as `Decimal`. It maps `Usage` to `usage` and removes `user_` from the tag keys.
3. `ingest.keys` turns `vol-0a1b2c3d4e5f60718` into the key `vol-0a1b2c3d4e5f60718`. An ARN such as `arn:aws:ec2:us-east-1:111111111111:volume/vol-0a1b2c3d4e5f60718` would give the same key (section 7.3).
4. The row goes into a batch insert and becomes `cost_line_item` 1207 (section 6.4). When the file is done, the service writes the counts and the period to `ingestion` 1.
5. Analysis run 1 starts with trigger `ingestion`. `AWS-EBS-UNATTACHED` reads inventory, and there are no `ebs_volume` rows yet, so it returns nothing. The 30 billing rows stay in the database until a scan supplies the volume's state.

### 18.3 Step 2: scan the account

The engineer starts a scan of us-east-1. `scanners.aws` calls `ec2:DescribeVolumes`. This is the part of the response for the volume:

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

The scanner turns it into a `ResourceRecord`. `ScanService` upserts that record by (`aws`, `111111111111`, `vol-0a1b2c3d4e5f60718`), which gives `resource` 311 (section 6.4). The same scan also finds a second volume, `vol-0b2c3d4e5f6071829`, with state `in-use` because instance `i-0c3d4e5f607182930` uses it. The scan succeeds and starts analysis run 2 with trigger `scan` and `scan_id = 1`.

### 18.4 Step 3: analysis run 2 creates finding 42

**Build the context.** `RuleContext.resources_by_type["ebs_volume"]` holds both volumes. `CostIndex` holds the billing totals for the window:

| `resource_key` | `usage_type` | `SUM(cost)` | Days covered |
|---|---|---|---|
| `vol-0a1b2c3d4e5f60718` | `USE1-EBS:VolumeUsage.gp3` | 8.000010 | 30 |
| `vol-0b2c3d4e5f6071829` | `USE1-EBS:VolumeUsage.gp3` | 3.999990 | 30 |

**Evaluate the rule.** The rule in section 8.1 checks one condition for each volume:

| Volume | `state` | `state == "available"` | Result |
|---|---|---|---|
| `vol-0a1b2c3d4e5f60718` | `available` | true | One `FindingDraft` |
| `vol-0b2c3d4e5f6071829` | `in-use` | false | Skipped |

The draft it returns:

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

**Fingerprint.** Join `provider`, `account_id`, `resource_key`, and `rule_id` with `:` to get `aws:111111111111:vol-0a1b2c3d4e5f60718:AWS-EBS-UNATTACHED`.

**Price it (section 8.4).**

| Check | Result |
|---|---|
| Keys to look up | `vol-0a1b2c3d4e5f60718`. It is not an Elastic IP, so there is no alternate key. The rule is not `AWS-EC2-STOPPED`, so no attached volumes are used instead. |
| Billing cost in the window | 8.000010 USD over 30 days covered |
| `monthly_cost` | 8.000010 x 30 / 30 = 8.000010, rounded half up to 8.00 |
| `cost_source` | `billing` |
| List-price estimate (not used, because billing data exists) | 0.08 x 100 = 8.00, the same amount |
| Severity | 8.00 is under 20, so `low` (R4.5) |
| Evidence added | `Cost basis: 8.00 USD billed over 30 days` |

**Where it lands (section 8.2).** No finding has this fingerprint, so the service inserts finding 42 with these values:

* `status = open`
* `first_seen_at` and `last_seen_at` set to the run time
* `last_run_id = 2`

The run counts it in `findings_new = 7`. The finding is now part of `total_monthly_waste`.

`GET /api/v1/findings/42` returns:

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

### 18.5 Step 4: acknowledge

The CI team agrees to remove the volume, and the engineer clicks "Acknowledge":

```http
PATCH /api/v1/findings/42
Content-Type: application/json

{"status": "acknowledged", "reason": "CI team approved removal"}
```

`FindingService` runs `UPDATE finding SET status = 'acknowledged', status_reason = 'CI team approved removal' WHERE id = 42`. An acknowledged finding still counts in monthly waste. If an analysis runs now, the rule returns the same fingerprint, so the service keeps `acknowledged` and refreshes the cost, evidence, `last_seen_at`, and `last_run_id`.

### 18.6 Step 5: generate the fix

`GET /api/v1/findings/42/remediation` runs the generator (section 9.5). Nothing is written to the database.

**Validate.** Each value taken from the finding must match its pattern from section 9.2:

| Value | Pattern | Result |
|---|---|---|
| `resource_id`: `vol-0a1b2c3d4e5f60718` | `^vol-[0-9a-f]{8}([0-9a-f]{9})?$` | Match |
| `region`: `us-east-1` | `^[a-z]{2}(-gov)?-[a-z]+-\d$` | Match |

**Quote.** `shlex.quote` leaves both values unchanged, because they contain only safe characters. A value with spaces or brackets gets single quotes: `CCO backup before delete` becomes `'CCO backup before delete'`.

**Fill the template.** The template is a plain function. It builds every command from fixed text plus the validated, quoted values. This is the complete `AWS-EBS-UNATTACHED` template:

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

`boto3_ec2` adds the `import boto3` and client lines in front of the call. `remediation.generator` validates each field in `checks`, calls the function, numbers the steps, and adds the risk and reversible flag from the registry entry. The result is exactly the JSON in section 9.1. Three design choices in this template:

* The backup snapshot carries the tag `cco:backup-of`. The wait step and the rollback find the snapshot by that tag, so the script does not need to capture the new snapshot ID.
* The delete waits until the snapshot is complete, so the volume is never deleted before its backup exists.
* The verify step uses `wait volume-deleted`, which treats "volume not found" as success instead of failing.

**When validation fails.** Suppose a tampered upload had set the resource ID to `vol-0a1b2c3d; rm -rf /`. The pattern check fails, and the generator returns no commands at all:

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

Quoting is a second layer. Even without the pattern check, `shlex.quote` would turn that value into the single argument `'vol-0a1b2c3d; rm -rf /'`. The shell would not run `rm`, and AWS would reject the argument as an invalid volume ID.

### 18.7 Step 6: the plan script, and what happens when it runs

The engineer selects finding 42 and clicks "Download script". `remediation.script` (section 9.4) writes this file. Each `run` and `check` line holds a `cli` string from section 9.1, unchanged.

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

**Dry run (the default).** The script prints every command and calls nothing. It needs no AWS credentials. The printed commands can be copied and pasted as they are.

```text
$ bash remediation-plan.sh
[09:30:02] ? aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text  (must print: available)
[09:30:02] + aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
[09:30:02] + aws ec2 wait snapshot-completed --region us-east-1 --owner-ids self --filters Name=tag:cco:backup-of,Values=vol-0a1b2c3d4e5f60718
[09:30:02] + aws ec2 delete-volume --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718
[09:30:02] + aws ec2 wait volume-deleted --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718
[09:30:02] Finding 42: dry run, nothing changed
```

**Real run, with the engineer's own credentials.** The precheck runs first, then the script asks before changing anything. The `create-snapshot` output below is shortened.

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

**When something is not as expected.** The script was run against a fake `aws` command for each of these cases:

| Situation | What the script does | `aws` commands run |
|---|---|---|
| Dry run | Prints all five commands | None |
| Normal run, answer `y` | Precheck passes, then backup, wait, delete, verify | 5 |
| Engineer answers anything other than `y` | Logs `Finding 42: skipped` and goes on to the next finding | 1 (the precheck) |
| Someone attached the volume after the scan | The precheck prints `in-use`, not `available`. The script logs the mismatch and skips the finding. | 1 |
| Someone already deleted the volume | The precheck prints an `InvalidVolume.NotFound` error, not `available`. The finding is skipped. | 1 |
| `create-snapshot` fails, for example because the engineer lacks permission | `set -e` stops the script with the AWS CLI exit code. The delete never runs, and the volume is untouched. | 2 |
| The snapshot takes longer than the waiter allows (40 checks, 15 seconds apart) | The wait fails and the script stops before the delete. Run the script again later. | 3 |

The precheck mismatch case:

```text
[09:31:10] ? aws ec2 describe-volumes --region us-east-1 --volume-ids vol-0a1b2c3d4e5f60718 --query 'Volumes[0].State' --output text  (must print: available)
[09:31:11] Precheck failed: expected 'available', got 'in-use'
[09:31:11] Finding 42: skipped
```

The failed backup case:

```text
[09:31:14] + aws ec2 create-snapshot --region us-east-1 --volume-id vol-0a1b2c3d4e5f60718 --description 'CCO backup before delete' --tag-specifications 'ResourceType=snapshot,Tags=[{Key=cco:backup-of,Value=vol-0a1b2c3d4e5f60718}]'
An error occurred (UnauthorizedOperation) when calling the CreateSnapshot operation: You are not authorized to perform this operation.
$ echo $?
254
```

After the normal run, AWS has a new snapshot, `snap-0e1f2a3b4c5d6e7f8`, tagged `cco:backup-of=vol-0a1b2c3d4e5f60718`, and the volume no longer exists. CCO itself has changed nothing. Its instance role cannot change anything.

### 18.8 Step 7: scan again, and finding 42 resolves

The engineer starts another scan of us-east-1. These rows change:

| Row | Change | Why |
|---|---|---|
| `scan` 2 | Inserted. Ends `succeeded`. | New scan |
| `resource` 311 | `gone = true`. `last_seen_at` stays at `09:05:40`. | Scan 2 covered account `111111111111` in us-east-1 and did not see the volume (R2.5) |
| `resource` 312 | Inserted: `snap-0e1f2a3b4c5d6e7f8`, type `ebs_snapshot`, `attributes.source_volume_id = vol-0a1b2c3d4e5f60718` | The backup the script made. It is younger than 90 days, so `AWS-SNAPSHOT-ORPHANED` ignores it for now. |
| `analysis_run` 3 | Inserted. `trigger = scan`, `scan_id = 2`. | The scan succeeded |
| `finding` 42 | `status = resolved`, `status_reason = remediated`, `resolved_at = 2026-12-11T09:45:43Z`. `last_run_id` stays 2. | See the decisions below |

The changed columns as JSON:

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

How run 3 decides, using the decisions in section 8.2:

1. The context leaves out resources marked `gone`. So `resources_by_type["ebs_volume"]` holds only `vol-0b2c3d4e5f6071829`. That volume is `in-use`, and the rule returns no draft.
2. Finding 42 is `acknowledged`, and this run did not produce its fingerprint, so the finding resolves.
3. Resource 311 is still in the database, marked `gone`, so the reason is `remediated`, not `data_removed`.

Waste drops from 287.45 to 279.45, and realized savings rise from 0.00 to 8.00. `GET /api/v1/summary` now returns:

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

The real response also has the breakdowns, the top findings, and the last run. The November billing rows for the volume stay in `cost_line_item`, because they are a true record of past spend.

What happens next:

* If the backup snapshot is still there after 90 days, its source volume is gone and no AMI uses it. `AWS-SNAPSHOT-ORPHANED` then reports it, which reminds the team to delete the backup.
* If a later scan or upload ever lists `vol-0a1b2c3d4e5f60718` as `available` again, the same fingerprint comes back. Finding 42 then returns to `open` (R3.8).
