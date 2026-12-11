# Requirements: Cloud Cost Optimizer & Remediation Engine (CCO)

## 1. Problem

Cloud accounts collect resources that cost money and do nothing. Common examples are disks that no server uses, IP addresses that point at nothing, servers with almost no CPU use, and backups of disks that no longer exist. Billing exports show the cost but not the reason. Engineers need a tool that finds this waste, shows what it costs per month, and gives the exact commands to remove it safely.

## 2. Goal

CCO ingests AWS and Azure billing exports (CSV or JSON) and resource inventories. It detects orphaned and idle resources, puts a monthly cost on each one, and generates the CLI commands or SDK code to remove them. A REST API exposes every function. A React dashboard shows the results.

## 3. Challenge constraints (from the brief)

| ID | Constraint | How CCO meets it |
|---|---|---|
| C1 | Python-based | FastAPI backend in Python 3.12 |
| C2 | API-first | Every function is a REST endpoint. The dashboard uses only the API. |
| C3 | Free database | PostgreSQL 16 in Docker for deployment. SQLite for local development and tests. |
| C4 | Dashboard | React + TypeScript single-page app built with Vite |
| C5 | Ingest AWS/Azure billing exports (JSON/CSV) | `R1` |
| C6 | Identify orphaned resources (unattached disks, idle VMs) | `R3` |
| C7 | Generate CLI commands or API logic to decommission waste | `R5` |
| C8 | MVP in 4 to 6 hours, 16 hours maximum | Milestones and priorities in `03-tasks.md` |

## 4. Users

| Persona | Goal | Main screens |
|---|---|---|
| FinOps analyst | Upload billing exports, see total waste, report savings | Overview, Data Sources |
| Platform engineer | Review each finding, copy or download remediation commands, mark findings as handled | Findings |
| Engineering manager | See monthly and annual savings and the trend over time | Overview, History |

## 5. Glossary

| Term | Meaning |
|---|---|
| Billing export | A file of cost line items from a cloud provider: AWS Cost and Usage Report (CUR), AWS or Azure FOCUS export, or Azure Cost Management export |
| FOCUS | FinOps Open Cost and Usage Specification. A common column format that AWS and Azure can both export. |
| Inventory | A list of resources with their current state (for example, "volume is unattached"). It comes from an uploaded JSON file or a live AWS scan. |
| Finding | One wasteful resource detected by one rule |
| Fingerprint | `provider:account_id:resource_key:rule_id`. It identifies the same finding across analysis runs. |
| Analysis run | One evaluation of all enabled rules against the current data |
| Remediation | The ordered steps (check, back up, act, verify) that remove the waste for one finding |

## 6. Functional requirements

Acceptance criteria use the EARS pattern: "WHEN trigger, THE SYSTEM SHALL response."

### R1. Billing export ingestion

| ID | Acceptance criterion | Priority |
|---|---|---|
| R1.1 | WHEN a user uploads a file to `POST /api/v1/ingestions`, THE SYSTEM SHALL detect the format from the header row or JSON keys. Supported formats: AWS CUR legacy, AWS CUR 2.0, FOCUS 1.x, and Azure Cost Management export. | P0 |
| R1.2 | WHEN the request includes `source_type`, THE SYSTEM SHALL use that format and skip detection. | P0 |
| R1.3 | THE SYSTEM SHALL accept `.csv`, `.json`, and gzip-compressed `.csv.gz` and `.json.gz` files. | P0 (gzip P1) |
| R1.4 | THE SYSTEM SHALL normalize every valid row to one `CostLineItem` (fields in `02-design.md` section 6.2). | P0 |
| R1.5 | IF a row fails validation, THE SYSTEM SHALL skip the row, count it as rejected, and keep up to 50 error samples with row number and reason. | P0 |
| R1.6 | IF no row is valid, THE SYSTEM SHALL return HTTP 422 and store the ingestion with status `failed`. | P0 |
| R1.7 | IF the file is larger than `CCO_MAX_UPLOAD_MB` (default 50), THE SYSTEM SHALL return HTTP 413 without parsing it. | P0 |
| R1.8 | WHEN a file with the same SHA-256 hash was already ingested, THE SYSTEM SHALL return HTTP 409 with the existing ingestion ID, unless the request sets `force=true`. With `force=true`, the new upload SHALL replace the earlier ingestion and its rows, and a failed forced upload SHALL keep the earlier one. WHEN a billing upload covers a period that earlier uploads for the same account cover, its rows SHALL replace theirs for that period. | P1 |
| R1.9 | THE SYSTEM SHALL exclude credit, refund, and tax line items from waste cost. | P0 |
| R1.10 | IF a row's currency is not USD, THE SYSTEM SHALL reject that row with the reason `unsupported currency`. | P0 |
| R1.11 | THE SYSTEM SHALL parse files as a stream and insert rows in batches, so that memory use does not grow with file size. | P1 |
| R1.12 | WHEN a user calls `DELETE /api/v1/ingestions/{id}`, THE SYSTEM SHALL delete the ingestion and its line items or resources, then run a new analysis. | P1 |

### R2. Inventory ingestion and live AWS scan

| ID | Acceptance criterion | Priority |
|---|---|---|
| R2.1 | WHEN a user uploads an inventory JSON file in the CCO inventory format (`02-design.md` section 6.3), THE SYSTEM SHALL store each resource with its type, state, region, size, attributes, metrics, and tags. | P0 |
| R2.2 | WHEN a user calls `POST /api/v1/scans/aws` with a list of regions, THE SYSTEM SHALL return HTTP 202 with a scan ID and run the scan in the background. | P1 |
| R2.3 | THE SYSTEM SHALL collect these AWS resources with read-only API calls: EBS volumes, Elastic IPs, EC2 instances with CloudWatch CPU and network metrics, EBS snapshots owned by the account, AMIs owned by the account, Application and Network Load Balancers with target health, and NAT gateways. | P1 (NAT P2) |
| R2.4 | IF AWS credentials are missing or a call returns AccessDenied, THE SYSTEM SHALL mark the scan `failed` with a message that names the missing permission or credential. It SHALL NOT return HTTP 500. | P1 |
| R2.5 | WHEN a scan finishes, THE SYSTEM SHALL mark resources from earlier scans of the same account and region as `gone` if the new scan did not see them. An inventory upload SHALL do the same for earlier uploaded resources of each account in the file. | P1 |
| R2.6 | WHEN a user calls `GET /api/v1/scans/{id}`, THE SYSTEM SHALL return the status (`queued`, `running`, `succeeded`, `failed`), resource count, and error message. | P1 |

### R3. Waste detection

| ID | Acceptance criterion | Priority |
|---|---|---|
| R3.1 | THE SYSTEM SHALL implement the rules in the rules catalog (section 7). Each rule has an ID, provider, resource type, condition, default thresholds, confidence, and recommended action. | P0 |
| R3.2 | WHEN an analysis runs, THE SYSTEM SHALL evaluate every enabled rule against the current inventory and the billing window. It SHALL create or update one finding per fingerprint. | P0 |
| R3.3 | WHERE no inventory exists for a resource, THE SYSTEM SHALL still run the billing-only rules (marked "billing" in section 7). Billing rows SHALL NOT create a finding for a resource that is in the inventory. | P0 |
| R3.4 | WHEN an ingestion or scan succeeds, THE SYSTEM SHALL start an analysis run automatically. | P0 |
| R3.5 | WHEN a user calls `POST /api/v1/analyses`, THE SYSTEM SHALL run an analysis and return its summary. | P0 |
| R3.6 | THE SYSTEM SHALL read rule thresholds from environment variables. `GET /api/v1/rules` SHALL return the values in effect. | P1 |
| R3.7 | WHEN a finding detected in an earlier run is not detected in a later run that covers the same account, THE SYSTEM SHALL set the finding status to `resolved` and record `resolved_at`. | P0 |
| R3.8 | WHEN a resolved finding is detected again, THE SYSTEM SHALL set its status to `open`. | P1 |
| R3.9 | WHEN a user sets a finding's status to `acknowledged` or `suppressed` (with a reason) through `PATCH /api/v1/findings/{id}`, THE SYSTEM SHALL keep that status across later runs while the finding is still detected. | P1 |

### R4. Cost quantification

| ID | Acceptance criterion | Priority |
|---|---|---|
| R4.1 | WHERE billing data exists for a finding's resource, THE SYSTEM SHALL set `monthly_cost` to the billed cost over the last `CCO_BILLING_WINDOW_DAYS` (default 30) days of data, scaled to 30 days. It SHALL set `cost_source` to `billing`. | P0 |
| R4.2 | WHERE no billing data exists, THE SYSTEM SHALL estimate `monthly_cost` from the bundled price table (us-east-1 list prices). It SHALL set `cost_source` to `estimate`. | P0 |
| R4.3 | WHEN a user calls `GET /api/v1/summary`, THE SYSTEM SHALL return: total open monthly waste, annual waste (monthly times 12), open and resolved finding counts, realized monthly savings (sum of findings resolved because the resource was removed or changed, not because its data was deleted), and breakdowns by category, provider, region, and account. | P0 |
| R4.4 | WHEN a user calls `GET /api/v1/costs/trend`, THE SYSTEM SHALL return daily billed cost grouped by service for the ingested billing period. | P1 |
| R4.5 | THE SYSTEM SHALL set a finding's severity from its monthly cost: `high` at USD 100 or more, `medium` at USD 20 or more, otherwise `low`. | P0 |

### R5. Remediation generation

| ID | Acceptance criterion | Priority |
|---|---|---|
| R5.1 | WHEN a user calls `GET /api/v1/findings/{id}/remediation`, THE SYSTEM SHALL return ordered steps of kind `precheck`, `backup`, `action`, and `verify`. Each step has a description and the commands for the finding's provider. | P0 |
| R5.2 | THE SYSTEM SHALL generate AWS CLI commands for AWS findings and Azure CLI commands for Azure findings. | P0 |
| R5.3 | THE SYSTEM SHALL generate a Python SDK snippet (boto3 for AWS) for each AWS action step. EC2 snippets SHALL default to `DryRun=True`. | P1 |
| R5.4 | THE SYSTEM SHALL include `--region` in every AWS CLI command. For EC2 actions that support it, the step SHALL also include a `--dry-run` variant. | P0 |
| R5.5 | IF a resource identifier or region does not match its pattern (`02-design.md` section 9.2), THE SYSTEM SHALL return the remediation with `blocked=true`, a reason, and no commands. | P0 |
| R5.6 | THE SYSTEM SHALL shell-quote every value placed in a command, even after the value passes validation. | P0 |
| R5.7 | WHEN a user calls `POST /api/v1/remediation-plans` with finding IDs, THE SYSTEM SHALL return a bash script that: starts with `set -euo pipefail`, runs in dry-run mode unless `DRY_RUN=0`, asks for confirmation before each action, and logs each step. | P1 |
| R5.8 | Each remediation SHALL state its risk (`low`, `medium`, `high`), whether the action can be undone, and how to roll back if a backup step exists. | P0 |
| R5.9 | THE SYSTEM SHALL NOT run any remediation command, and its IAM role SHALL NOT have permission to change resources. | P0 |

### R6. API

| ID | Acceptance criterion | Priority |
|---|---|---|
| R6.1 | THE SYSTEM SHALL serve all functions as JSON REST endpoints under `/api/v1`. It SHALL serve the OpenAPI 3.1 document at `/openapi.json` and interactive docs at `/docs`. | P0 |
| R6.2 | IF a request fails, THE SYSTEM SHALL return `{"error": {"code", "message", "details"}}` with the matching HTTP status. | P0 |
| R6.3 | List endpoints SHALL accept `page` and `page_size` (maximum 200) and return `items`, `total`, `page`, and `page_size`. | P0 |
| R6.4 | THE SYSTEM SHALL serve `GET /healthz` (process is up) and `GET /readyz` (database answers). | P0 |
| R6.5 | WHERE `CCO_API_KEY` is set, THE SYSTEM SHALL require the header `X-API-Key` on every `/api/v1` request and return HTTP 401 if it is missing or wrong. | P2 |
| R6.6 | THE SYSTEM SHALL add an `X-Request-ID` header to every response and include the same ID in its log lines. | P1 |

### R7. Dashboard

| ID | Acceptance criterion | Priority |
|---|---|---|
| R7.1 | The Overview page SHALL show: KPI cards (monthly waste, annual waste, open findings, realized savings), waste by category, waste by provider and region, daily spend trend, and the 10 most expensive open findings. | P0 (trend P1) |
| R7.2 | The Findings page SHALL show a table that can be filtered by provider, rule, region, status, and minimum cost, sorted by any column, and paged. | P0 |
| R7.3 | WHEN a user selects a finding, THE SYSTEM SHALL show a detail panel with evidence, cost, remediation steps in tabs per format, a copy button per command, and status actions. | P0 |
| R7.4 | WHEN a user selects several findings and clicks "Download script", THE SYSTEM SHALL download the bash script from `R5.7`. | P1 |
| R7.5 | The Data Sources page SHALL support drag-and-drop upload with a result summary (rows ingested, rows rejected, error samples), a list of past ingestions, a live AWS scan form with status polling, and a "Load demo data" button. | P0 (scan form P1) |
| R7.6 | The Rules page SHALL list each rule with its description, thresholds, and open finding count. | P1 |
| R7.7 | The History page SHALL show analysis runs and a chart of open waste and realized savings per run. | P2 |
| R7.8 | Every page SHALL show a loading state, an error state, and an empty state. The empty state offers "Load demo data". | P0 |
| R7.9 | The dashboard SHALL call the API only through the client generated from the OpenAPI contract. | P0 |

### R8. Demo data

| ID | Acceptance criterion | Priority |
|---|---|---|
| R8.1 | `scripts/generate_samples.py` SHALL write deterministic sample files (fixed random seed) for every supported format, plus matching inventories. | P0 |
| R8.2 | `samples/EXPECTED_FINDINGS.md` SHALL list every finding the samples must produce, with its monthly cost and the total. | P0 |
| R8.3 | WHERE `CCO_DEMO_MODE=true`, `POST /api/v1/demo/seed` SHALL load the bundled samples and run an analysis. WHERE it is false, the endpoint SHALL return HTTP 404. | P0 |

### R9. Packaging and deployment

| ID | Acceptance criterion | Priority |
|---|---|---|
| R9.1 | One Docker image SHALL contain the API and the built dashboard. It SHALL run as a non-root user and define a health check. | P1 |
| R9.2 | `docker compose up` SHALL start the app and PostgreSQL locally. Running without Docker SHALL use SQLite. | P1 |
| R9.3 | Terraform SHALL create one EC2 instance and its supporting resources in the default VPC (`02-design.md` section 13). The security group SHALL allow HTTP only from the operator's IP address, unless `public_access` is set for the evaluation instance. (Changed during the build, prompt 12: evaluators open the hosted URL, so the human chose to open it to everyone and keep the live scan on.) | P1 |
| R9.4 | `scripts/teardown.sh` SHALL remove demo waste (resources tagged `cco:demo=true` and backup snapshots tagged `cco:backup-of` that remediation scripts created) and run `terraform destroy`. `scripts/verify_teardown.sh` SHALL list any remaining CCO resources in `eu-north-1` (the project Region) and `us-east-1` (where global services keep CloudWatch Logs and WAF resources), and exit non-zero if any remain. | P0 |

## 7. Rules catalog

"Needs" says which data a rule requires. "Inventory" means an uploaded inventory or a live scan. "Billing" means a billing export alone is enough.

| Rule ID | Provider | Resource | Condition (default thresholds) | Needs | Confidence | Recommended action | Priority |
|---|---|---|---|---|---|---|---|
| `AWS-EBS-UNATTACHED` | AWS | EBS volume | State is `available` (attached to nothing) | Inventory | High | Snapshot, then delete the volume | P0 |
| `AWS-EIP-IDLE` | AWS | Elastic IP | No association, or billing usage type contains `IdleAddress` | Inventory or billing | High | Release the address | P0 |
| `AWS-EC2-IDLE` | AWS | EC2 instance | Running, average CPU below 5% and maximum CPU below 15% over 14 days, with at least 7 days of data | Inventory | Medium | Stop the instance, or resize it | P0 |
| `AWS-EC2-STOPPED` | AWS | EC2 instance | Stopped for more than 30 days while attached volumes are still billed | Inventory | High | Create an AMI, then terminate | P0 |
| `AWS-SNAPSHOT-ORPHANED` | AWS | EBS snapshot | Older than 90 days, source volume no longer exists, and no AMI owned by the account uses it | Inventory | Medium | Delete the snapshot | P0 |
| `AWS-ELB-IDLE` | AWS | ALB or NLB | No healthy targets, or billed load balancer hours with almost no capacity units (LCU sum below 1) over the window | Inventory or billing | Medium | Delete the load balancer | P1 |
| `AWS-NAT-IDLE` | AWS | NAT gateway | Billed NAT hours with less than 1 GB processed over the window | Billing | Medium | Delete the NAT gateway and release its IP | P2 |
| `AZ-DISK-UNATTACHED` | Azure | Managed disk | `diskState` is `Unattached` | Inventory | High | Snapshot, then delete the disk | P0 |
| `AZ-PIP-UNASSOCIATED` | Azure | Public IP | No IP configuration | Inventory | High | Delete the public IP | P0 |
| `AZ-VM-STOPPED-NOT-DEALLOCATED` | Azure | Virtual machine | Power state is `stopped` but not `deallocated`. Azure still bills compute in this state. | Inventory | High | Deallocate the VM | P0 |
| `AZ-SNAPSHOT-OLD` | Azure | Snapshot | Older than 90 days and its source disk no longer exists | Inventory | Medium | Delete the snapshot | P1 |

## 8. Non-functional requirements

| ID | Requirement |
|---|---|
| N1 Performance | Ingest a 100,000-row CUR CSV in under 30 seconds on a laptop. `GET /api/v1/findings` answers in under 300 ms at the 95th percentile with 10,000 findings. |
| N2 Security | Read-only IAM policy. Identifier validation and shell quoting for generated commands. Upload size limit. IMDSv2 required on EC2. No SSH port open (access through SSM). Encrypted root volume. No secrets in the repository. |
| N3 Reliability | Database schema managed with Alembic migrations. Each analysis run is one transaction. Ingestion is idempotent by file hash. |
| N4 Quality | Backend coverage at or above 80% (core packages at or above 90%). `ruff` reports no errors. Frontend type check, lint, and tests pass. CI is green on `main`. |
| N5 Portability | Tests run on SQLite in CI. One CI job also runs them on PostgreSQL (P2). |
| N6 Operability | JSON log lines with request ID, method, path, status, and duration. |
| N7 Cost | Total AWS spend for the challenge stays under USD 2 and inside Free plan credits. (Changed during the build, prompt 12: the public evaluation instance adds about 0.70 USD a day until the evaluation ends, still paid from credits.) |
| N8 Documentation | A new developer can start the app locally with 5 commands or fewer by following the README. |

## 9. Out of scope

* Running remediation commands from the application.
* Google Cloud.
* Pulling CUR files directly from S3. (Listed as a next step.)
* Users, roles, and multiple tenants.
* Rightsizing advice beyond "idle", and Reserved Instance or Savings Plan analysis.
* Cost forecasting.
* An LLM-based explanation feature.

## 10. Assumptions and open questions

| ID | Assumption | How to check |
|---|---|---|
| A1 | The column names in `02-design.md` section 7.1 match real exports. Real exports can add or rename columns. | Compare against AWS Data Exports and Azure Cost Management documentation during task T1.4. Record any change in the design. |
| A2 | The CUR resource ID for an idle public IPv4 address can be either the allocation ID or the IP address. | Detect both forms. A finding keyed by an IP address is `blocked`, with the reason that a scan must first supply the allocation ID; commands need the allocation ID. (Changed during the build: the generator never guesses the allocation ID.) |
| A3 | The new AWS account will have almost no billing data. | The live demo uses inventory from the live scan with estimated costs. Billing analysis uses the sample exports. |
| A4 | Age, lookback, and CPU thresholds can be loosened for the live demo, because the demo resources are minutes old and the first boot builds the image. | Set `CCO_RULE_EC2_IDLE_LOOKBACK_DAYS=1`, `CCO_RULE_EC2_IDLE_MIN_DAYS=0`, `CCO_RULE_EC2_IDLE_CPU_AVG_PCT=50`, `CCO_RULE_EC2_IDLE_CPU_MAX_PCT=100`, and `CCO_RULE_SNAPSHOT_AGE_DAYS=0` on the deployed instance only, when Terraform's `live_demo_thresholds` is true (`LIVE_DEMO_THRESHOLDS=1`). (Changed during the build: the public evaluation instance keeps the defaults, because the loosened CPU limits also flag the sample decoy instances, which would show 23 demo findings instead of 19.) |
| A5 | Prices in the bundled table are us-east-1 list prices on the build date. The live demo runs in eu-north-1, where prices are similar but not identical. | The dashboard labels these costs "estimate (us-east-1 list price)". |
| A6 | The AWS project uses the new AWS experience with the selected Region `eu-north-1`. Its service control policies block Regional resources in other Regions. | `specs/04-aws-runbook.md` section 1. |
