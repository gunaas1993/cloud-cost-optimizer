# Tasks: Cloud Cost Optimizer & Remediation Engine (CCO)

The AI agent works through these tasks in order and checks each box when its "Done when" check passes. Each task names the requirements it covers (`01-requirements.md`) and the design sections it follows (`02-design.md`, written as `D` plus the section number).

Priority labels:

* **P0**: part of the MVP. Never cut.
* **P1**: expected in the submission. Cut only after P2 is gone.
* **P2**: optional. Cut first.

## Time budget

The clock starts with the first prompt of the build session.

| Milestone | Content | Budget | Clock at end |
|---|---|---|---|
| M0 | Bootstrap | 20 min | 0:20 |
| M1 | Data layer and ingestion | 60 min | 1:20 |
| M2 | Rules, cost, analysis, findings API | 60 min | 2:20 |
| M3 | Remediation generator | 35 min | 2:55 |
| M4 | API hardening and contract | 20 min | 3:15 |
| M5 | React dashboard | 75 min | 4:30 |
| M6 | Live AWS scanner | 35 min | 5:05 |
| M7 | Docker, Terraform, deploy | 40 min | 5:45 |
| M8 | Live demo and screenshots | 25 min | 6:10 |
| M9 | README, deck, prompts.md | 35 min | 6:45 |
| M10 | Teardown and submission | 20 min | 7:05 |

MVP checkpoint: M0 to M5 plus a short README is the MVP. Target it by 4:30.

Cut rule: at 5:00 elapsed, compare progress with this table. If behind by more than 30 minutes, drop every remaining P2 task. At 8:00 elapsed, drop remaining P1 tasks except M7 deploy and M10 teardown. The hard limit is 16:00.

## M0. Bootstrap (P0)

- [x] **T0.1** Initialize git. Add `.gitignore` (Python, Node, `.env`, `*.db`, `.terraform/`, `*.tfstate*`, `frontend/dist/`), `.editorconfig`, MIT `LICENSE`, a stub `README.md`, and a `Makefile` with targets `dev`, `test`, `lint`, `fmt`, `samples`, `gen-api`, `docker-up`, `smoke`.
  * Refs: D4
  * Done when: `git status` is clean after the first commit.
- [x] **T0.2** Create the backend with `uv`: `pyproject.toml`, app factory in `app/main.py`, `app/config.py`, `GET /healthz`, JSON logging, ruff and pytest settings, and one passing test.
  * Refs: R6.4, D3, D5
  * Done when: `make test` and `make lint` pass, and `curl localhost:8000/healthz` returns `{"status":"ok"}`.
- [x] **T0.3** Create the frontend with Vite (React + TypeScript), Tailwind v4, React Router, TanStack Query, the sidebar layout with 5 empty pages, Vitest, and the `/api` dev proxy.
  * Refs: R7, D11.1, D11.4
  * Done when: `npm run build`, `npm run lint`, and `npm test` pass.
- [x] **T0.4** Add `.github/workflows/ci.yml` with two jobs. Backend: ruff and pytest with coverage. Frontend: lint, type check, test, and build.
  * Refs: N4
  * Done when: the workflow file passes `actionlint` if installed, or a careful review if not.
- [x] **T0.5** Create the public GitHub repository `cloud-cost-optimizer` with `gh repo create --public --source . --push`.
  * Done when: CI runs on GitHub and passes.

**Checkpoint M0:** push, and report the repository URL.

## M1. Data layer and ingestion (P0)

- [x] **T1.1** Write SQLAlchemy models for all six tables and the first Alembic migration. Add the session dependency. Support SQLite and PostgreSQL URLs.
  * Refs: N3, D6.1
  * Done when: `alembic upgrade head` works on SQLite, and a test creates and reads each table.
- [x] **T1.2** Write `ingest/keys.py` (resource key normalization) with unit tests for every row of the table in D7.3.
  * Refs: R1.4, D7.3
  * Done when: tests pass.
- [x] **T1.3** Write `scripts/generate_samples.py`. Generate all sample files and `samples/EXPECTED_FINDINGS.md`. Commit the files.
  * Refs: R8.1, R8.2, D16
  * Done when: running the script twice produces identical files (compare checksums).
- [x] **T1.4** Write failing tests first, then format detection and the four billing parsers (CSV, JSON, gzip) with row validation, charge type mapping, currency check, and error samples. Check the column names in D7.1 against current AWS and Azure documentation. Update D7.1 if they differ.
  * Refs: R1.1 to R1.5, R1.9, R1.10, R1.11, D7.1, D7.2, D7.4
  * Done when: each sample file parses with the expected row count. A file with injected bad rows reports the right rejected count and reasons. An unknown header returns `unknown_format`.
- [x] **T1.5** Write the inventory JSON parser and document the format in `docs/inventory-format.md`.
  * Refs: R2.1, D6.3
  * Done when: both sample inventories load. Missing required fields produce clear errors.
- [x] **T1.6** Write the ingestion service and the endpoints `POST`, `GET` (list and one), and `DELETE /api/v1/ingestions`. Include the size limit, the SHA-256 duplicate check (`force=true` replaces the earlier ingestion, D7.5), and batch inserts.
  * Refs: R1.6, R1.7, R1.8, R1.12, R6.3, D10
  * Done when: API tests cover 201, 409, a forced re-upload that leaves one ingestion and no doubled cost rows, a failed forced re-upload that keeps the earlier one, an overlapping export that replaces the earlier rows, 413, 422, list paging, and delete.

**Checkpoint M1:** push. CI is green.

## M2. Rules, cost, analysis, findings API (P0)

- [x] **T2.1** Write the rule framework: `Rule` protocol, `RuleContext`, `CostIndex`, registry, and thresholds from settings.
  * Refs: R3.1, R3.6, D8.1, D8.3
  * Done when: a test registers a fake rule and the registry returns it. A disabled rule is skipped.
- [x] **T2.2** Write `pricing.py` with the D8.5 table and the cost attribution function.
  * Refs: R4.1, R4.2, R4.5, D8.4, D8.5
  * Done when: unit tests cover billing-based cost, scaling to 30 days, the alternate Elastic IP key, estimates per resource type, the unknown instance type, and the severity bands.
- [x] **T2.3** Write the AWS rules: `AWS-EBS-UNATTACHED`, `AWS-EIP-IDLE` (inventory and billing paths), `AWS-EC2-IDLE`, `AWS-EC2-STOPPED`, `AWS-SNAPSHOT-ORPHANED`. Write the tests first, with one positive and one negative case per rule, and an edge case at each threshold.
  * Refs: R3.1, R3.3, D8, rules catalog
  * Done when: tests pass.
- [x] **T2.4** (P1) Write `AWS-ELB-IDLE`, with tests.
  * Refs: R3.1
  * Done when: tests pass.
- [x] **T2.5** (P2) Write `AWS-NAT-IDLE`, with tests.
  * Refs: R3.1
  * Done when: tests pass.
- [x] **T2.6** Write the Azure rules: `AZ-DISK-UNATTACHED`, `AZ-PIP-UNASSOCIATED`, `AZ-VM-STOPPED-NOT-DEALLOCATED`, and (P1) `AZ-SNAPSHOT-OLD`, with tests.
  * Refs: R3.1
  * Done when: tests pass.
- [x] **T2.7** Write the analysis service: one transaction, upsert by fingerprint, the lifecycle transitions (D8.2 "Where a finding lands after a run"), the `Cost basis` evidence item, the run record with `ingestion_id` or `scan_id`, the lock, and an automatic run after each ingestion.
  * Refs: R3.2, R3.4, R3.5, R3.7, R3.8, R3.9, D8.2
  * Done when: a test runs analysis twice with a resource removed in between, and the finding becomes `resolved`. A suppressed finding stays suppressed. A resolved finding that comes back becomes `open`.
- [x] **T2.8** Write the golden test. Load the samples, run analysis, and compare the findings and the total with `EXPECTED_FINDINGS.md`. If a P1 or P2 rule is cut, mark its expected rows as skipped in the test and in the file.
  * Refs: R8.2, D15, D16
  * Done when: the test passes and every decoy produces no finding.
- [x] **T2.9** Write the endpoints `/analyses`, `/findings` (filters, sort, paging), `GET /findings/{id}`, `PATCH /findings/{id}`, `/rules`, `/summary`, and (P1) `/costs/trend`.
  * Refs: R3.5, R3.6, R3.9, R4.3, R4.4, R6.3, D10
  * Done when: API tests cover each filter, each sort key, paging limits, the PATCH validation (reason required for `suppressed`), and the summary totals against the golden data.

**Checkpoint M2:** push. CI is green. Report the golden total and the finding count.

## M3. Remediation generator (P0)

- [x] **T3.1** Write `remediation/validators.py` with the D9.2 patterns. Write the tests first, including every injection case listed in D9.2.
  * Refs: R5.5, R5.6, D9.2
  * Done when: tests pass. Each malicious input is blocked.
- [x] **T3.2** Write the templates for every implemented rule (D9.3): CLI, precheck `expect` value, dry-run CLI, SDK snippet (P1), verify step, risk, reversible flag, rollback text, and notes. Follow the `AWS-EBS-UNATTACHED` template in D18.6. Check each command, query, and waiter against current AWS CLI and Azure CLI documentation, and update D9.3 if they differ.
  * Refs: R5.1 to R5.4, R5.8, D9.1, D9.3, D18.6
  * Done when: snapshot tests store the expected output for one finding per rule, and the `AWS-EBS-UNATTACHED` output equals the JSON in D9.1.
- [x] **T3.3** Write `GET /api/v1/findings/{id}/remediation`.
  * Refs: R5.1, D10
  * Done when: API tests cover a normal finding, a blocked finding, and 404.
- [x] **T3.4** (P1) Write the script builder and `POST /api/v1/remediation-plans`.
  * Refs: R5.7, D9.4, D18.7
  * Done when: the script for finding 42 matches D18.7, and the generated script passes `bash -n` (and `shellcheck` if installed). With a fake `aws` binary on `PATH`: `DRY_RUN=1` and `DRY_RUN=true` print the commands and run none; `DRY_RUN=0` runs them in order; a precheck mismatch skips the finding; a failing backup stops the script before the action.

**Checkpoint M3:** push. CI is green.

## M4. API hardening and contract

- [x] **T4.1** (P0) Add the error envelope and exception handlers for 404, 409, 413, 422, and 500.
  * Refs: R6.2
  * Done when: tests check the envelope for each status.
- [x] **T4.2** (P1) Add request ID middleware and request logging.
  * Refs: R6.6, N6
  * Done when: a test checks the `X-Request-ID` header.
- [x] **T4.3** (P0) Add `POST /api/v1/demo/seed`, `GET /readyz`, and `GET /api/v1/meta`.
  * Refs: R6.4, R8.3
  * Done when: tests cover demo mode on and off, and `readyz` with a working and a broken database.
- [x] **T4.4** (P2) Add the optional API key check.
  * Refs: R6.5
  * Done when: tests cover the key set and missing, set and wrong, set and correct, and unset.
- [x] **T4.5** (P0) Write `scripts/export_openapi.py` and `make gen-api`. Generate `docs/openapi.json` and `frontend/src/api/schema.d.ts`. Add the CI drift check.
  * Refs: R6.1, R7.9, D11.3
  * Done when: `make gen-api && git diff --exit-code` passes.
- [x] **T4.6** (P2) Add a CI job that runs the backend tests against a PostgreSQL 16 service container.
  * Refs: N5
  * Done when: the job passes on GitHub.

**Checkpoint M4:** push. CI is green. Open `/docs` and confirm every endpoint is listed.

## M5. React dashboard (P0)

- [x] **T5.1** Write the API client (`openapi-fetch` with the generated types), TanStack Query hooks, and the shared components: `KpiCard`, `DataTable`, `CodeBlock` (with copy), `StatusBadge`, `EmptyState`, `ErrorState`.
  * Refs: R7.8, R7.9, D11
  * Done when: the type check passes and component tests cover the copy button.
- [x] **T5.2** Write the Overview page.
  * Refs: R7.1, D11.2
  * Done when: with demo data loaded, the KPI values match `GET /summary`, and all charts render.
- [x] **T5.3** Write the Findings page with filters, sort, paging, the detail drawer, remediation tabs, status actions, and (P1) "Download script".
  * Refs: R7.2, R7.3, R7.4
  * Done when: in the browser, a filter changes the results. Suppress asks for a reason and updates the row. Copy puts the command on the clipboard. The downloaded script matches the API output.
- [x] **T5.4** Write the Data Sources page with upload, the ingestion list, the "Load demo data" button, and (P1) the scan form with polling.
  * Refs: R7.5
  * Done when: uploading each sample file shows the right row counts. A bad file shows the error samples.
- [x] **T5.5** (P1) Write the Rules page. (P2) Write the History page.
  * Refs: R7.6, R7.7
  * Done when: both pages show data from the API.
- [x] **T5.6** (P0) Serve `frontend/dist` from FastAPI with the SPA fallback.
  * Refs: D11.4
  * Done when: after `npm run build`, `http://localhost:8000/findings` loads the dashboard and `/api/v1/summary` still returns JSON.
- [x] **T5.7** (P1) Write `scripts/screenshots.py` (Playwright) to capture each page into `docs/screenshots/`.
  * Done when: the 5 page images exist and show demo data.

**Checkpoint M5 (MVP):** push. CI is green. Show the screenshots to the human. Write a short README quick start if one does not exist yet.

## M6. Live AWS scanner (P1)

- [x] **T6.1** Write `scanners/aws.py`. Use paginators. Collect volumes, addresses, instances with CloudWatch metrics from `GetMetricData`, snapshots, own AMIs, load balancers with target health, and (P2) NAT gateways. Return records in the D6.3 shape.
  * Refs: R2.3, D6.3
  * Done when: moto tests create each resource type and the scanner returns the expected records.
- [x] **T6.2** Write the scan service and the endpoints `POST /scans/aws`, `GET /scans`, and `GET /scans/{id}`. Run the scan as a background task. Mark unseen resources as `gone`. Map credential and permission errors to clear messages. Start an analysis after a successful scan.
  * Refs: R2.2, R2.4, R2.5, R2.6, R3.4
  * Done when: tests cover success, no credentials, AccessDenied, and the `gone` marking.
- [x] **T6.3** Write `infra/terraform/policies/scanner-readonly.json` with the actions in D13. Add a test that fails if the policy contains any action that does not start with `Describe`, `Get`, or `List`.
  * Refs: R5.9, N2
  * Done when: the test passes.
- [x] **T6.4** Write `tests/test_worked_example.py`, which replays D18 against moto: create the volume, upload a CUR 2.0 fixture, scan, acknowledge, get the remediation and the script, delete the volume in moto, and scan again.
  * Refs: R3.7, R4.1, R5.1, R5.7, D6.4, D18
  * Done when: after replacing generated IDs and times, the `cost_line_item`, `resource`, and `finding` rows equal the JSON rows in D6.4; run 3 has one fewer open finding, 8.00 less waste, and 8.00 more realized savings than run 2; finding 42 moves from `open` to `acknowledged` to `resolved` with reason `remediated`, and realized savings equal its monthly cost.

**Checkpoint M6:** push. CI is green. If the human's AWS login works, run one local scan against the real account and report the result.

## M7. Docker, Terraform, deploy (P1)

- [x] **T7.1** Write the multi-stage `Dockerfile` (Node build stage, Python runtime stage, non-root user, `HEALTHCHECK`) and `docker-compose.yml` (app, `postgres:16`, named volume, Alembic migration on start). Write `make smoke`.
  * Refs: R9.1, R9.2, D15
  * Done when: `make smoke` passes on the laptop with PostgreSQL.
- [x] **T7.2** Write `scripts/teardown.sh` and `scripts/verify_teardown.sh` before any cloud resource exists. `teardown.sh` deletes resources tagged `cco:demo=true` and snapshots tagged `cco:backup-of`, then runs `terraform destroy`. The verify script checks `eu-north-1` and `us-east-1` for: instances, volumes, snapshots owned by the account, Elastic IPs, NAT gateways, load balancers, security groups other than `default`, and IAM roles and instance profiles whose names start with `cco`. It exits non-zero if anything remains.
  * Refs: R9.4
  * Done when: `bash -n` passes for both. The verify script runs against the empty account and reports clean.
  * Note (2026-12-11): the project's service control policy denies every call in `us-east-1`, so nothing can exist there. The verify script reports those denials as clean, and fails on any other error. It also checks AMIs owned by the project, and prints only AWS error codes, never messages, because messages name the account.
- [x] **T7.3** Write the Terraform in `infra/terraform/` as described in D13, plus `scripts/deploy/redeploy.sh`. Add `terraform fmt -check` and `terraform validate` to CI.
  * Refs: R9.3, N2
  * Done when: `terraform validate` passes and `terraform plan` shows only the expected resources.
- [x] **T7.4** Deploy. The human confirms `aws sts get-caller-identity --profile cco` works. The agent runs `terraform apply` in `eu-north-1` with `operator_cidr` set to the human's current IP, then waits for `/healthz` on the output URL.
  * Refs: R9.3
  * Done when: the dashboard loads from the public URL, and `curl` from another IP address fails or times out.
  * Result (2026-12-11): healthy about 5 minutes after launch. From the operator IP, `/healthz`, `/readyz`, `/api/v1/meta`, and the dashboard answer, and port 22 is closed. The security group has one ingress rule, TCP 80 from a /32. HTTP probes from two outside networks (check-host.net nodes in Iran and Japan) timed out.
  * Note: in this project, SSM Run Command returns `AccessDenied` for the operator role, so `scripts/deploy/redeploy.sh` cannot run here. Redeploy with `terraform apply -replace=aws_instance.app` instead.

**Checkpoint M7:** push. Report the URL, instance ID, and cost per hour.

## M8. Live demo and evidence (P1)

- [x] **T8.1** Write `scripts/demo/seed_waste.sh` and its cleanup by tag inside `teardown.sh`. The cleanup also covers the backup snapshots that remediation scripts create (`cco:backup-of`).
  * Refs: D14
  * Done when: the script creates the three demo resources with both tags.
- [x] **T8.2** Run the demo sequence in D14. Capture screenshots into `docs/screenshots/live-*.png`. Record the scan results and the script output in `docs/live-demo.md`.
  * Refs: D14
  * Done when: the rescan shows the three demo findings as `resolved` and realized savings above 0.

**Checkpoint M8:** push.

## M9. Documentation and deck (P0)

- [x] **T9.1** Write the README: what CCO does, the architecture diagram, the journey map table (design section 2.1) with links to the journey diagrams, quick start (5 commands or fewer), Docker quick start, curl examples, the rules table, the safety model, deploy and teardown, testing, how the project was built with AI (spec-driven, prompt log, hooks), limitations, and next steps.
  * Refs: N8
  * Done when: a fresh clone followed by the quick start works.
- [x] **T9.2** Write `docs/architecture.md` for human readers. Include, updated to match the final code: the architecture diagram (D1), the module map (D5.2), the 7 user journeys in product view (D2), the 7 solution sequences (D12), the ingestion, analysis, cost attribution, and remediation flows (D7.5, D8.1, D8.2, D8.4, D9.5), the finding lifecycle and landing decisions, the sample records (D6.4), the worked example with its real script (D18), and the deploy and teardown sequences (D13). Add the main decisions with reasons.
  * Done when: every Mermaid diagram renders on GitHub, and each solution sequence matches the endpoint, service, and table names in the code.
- [x] **T9.3** Write the deck in `docs/deck/deck.md` with Marp, following the outline in `05-execution-playbook.md`. Export `deck.pptx` and `deck.pdf` with `npx @marp-team/marp-cli`.
  * Done when: both exports open, and every slide is readable at 16:9.
  * Note (2026-12-11): `build.sh` also exports `index.html`, the slides for GitHub Pages (T9.5).
- [x] **T9.4** Review `prompts.md`: Session 0 is present, every build prompt is present, and a summary at the top states the prompt count, total elapsed time, and the time the MVP was reached.
  * Done when: the count matches the number of human prompts in the build session.
- [x] **T9.5** Record the product demo video on the live URL (added 2026-12-11, prompt 13). `scripts/demo/record_demo.py` drives the dashboard with captions and a visible cursor: it uploads the 4 demo files, explores and filters findings, opens a finding's fix, triages, downloads a plan script, uploads `samples/aws_inventory_after_fix.json` to book realized savings, then shows History, Rules, a live scan, and the API docs. It puts the demo data back afterwards. Add the video to the deck, and publish the deck on GitHub Pages from `docs/`.
  * Refs: N8, R8.3
  * Done when: the video plays on its slide at https://gunaas1993.github.io/cloud-cost-optimizer/deck/, the PowerPoint has the video embedded, the deck has no placeholders, and the live app shows the 19 documented findings again.

**Checkpoint M9:** push. CI is green.

## M10. Teardown and submission (P0)

- [x] **T10.1** Run `scripts/teardown.sh`, then `scripts/verify_teardown.sh`. Save the output with the date to `docs/teardown-report.md`.
  * Refs: R9.4
  * Done when: the verify script exits 0.
  * Note (2026-12-11): T10.1 ran right after the M8 evidence and before M9, as runbook section 8 asks, so nothing kept running while the docs were written. The verify script printed `CLEAN`. See `docs/teardown-report.md`.
- [ ] **T10.2** The human closes the AWS project and then its management account in AWS Settings, and saves the closure confirmations. The agent adds the confirmation (no personal data) to `docs/teardown-report.md` and drafts `docs/submission.md`.
  * Done when: `docs/submission.md` lists the Tagle Tag summary, the repository link, the `prompts.md` link, the deck links, and the teardown confirmation.
  * Status (2026-12-11): `docs/submission.md` has every link and the Tagle Tag, taken from the quiz result page the human linked in prompt 0.15 (prompt 13 asked for no placeholders). It waits only for the closure dates, which only the human can provide.

- [x] **T10.3** Deploy the public evaluation instance (added 2026-12-11, prompts 11 and 12): `PUBLIC_ACCESS=1 scripts/deploy/deploy.sh`, with the demo data loaded at first boot. Put the URL in the README, `docs/submission.md`, and the deck. Tear it down with T10.1's scripts when the evaluation ends, before T10.2.
  * Refs: R9.3
  * Done when: the URL answers from outside the operator's network, the overview shows the demo findings, and a live scan from the URL succeeds.
  * Result (2026-12-11): http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com. `/healthz` returned 200 from check-host.net nodes in Hungary, Israel, and the US. The overview shows the documented 19 findings and 416.48 USD a month. A live scan from the URL succeeded with the instance role and found 3 resources (the instance, its volume, and its Elastic IP) and no new findings. The first deploy used the A4 thresholds, which also flagged 4 sample decoy instances (23 findings), so A4 became opt-in (`LIVE_DEMO_THRESHOLDS=1`) and the instance was replaced; the Elastic IP kept the URL.

**Checkpoint M10:** final push. Make sure the repository is public. Stop the clock.

## Traceability

| Requirement group | Tasks |
|---|---|
| R1 Billing ingestion | T1.2, T1.4, T1.6 |
| R2 Inventory and scan | T1.5, T6.1, T6.2 |
| R3 Detection | T2.1, T2.3 to T2.8 |
| R4 Cost | T2.2, T2.9 |
| R5 Remediation | T3.1 to T3.4, T6.3, T6.4 |
| R6 API | T0.2, T1.6, T2.9, T4.1 to T4.5 |
| R7 Dashboard | T0.3, T5.1 to T5.7 |
| R8 Demo data | T1.3, T2.8, T4.3 |
| R9 Deployment | T7.1 to T7.4, T10.1, T10.3 |
| N1 Performance | `scripts/perf_check.py`, run in the final check (prompt 14): 100,000 CUR rows in 2.7 s, findings list p95 15 ms with 10,000 findings |
| N2 to N8 | Covered by the tasks that cite them and by CI (N4, N5) |
