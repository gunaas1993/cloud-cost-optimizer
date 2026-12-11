# AGENTS.md: a guide for reviewers and their AI agents

Cloud Cost Optimizer & Remediation Engine (CCO) was built for the Andela 2026 New Hire Challenge. It reads AWS and Azure billing exports, resource inventories, and a read-only live AWS scan. It finds idle and orphaned resources, prices them, and generates remediation commands that it never runs itself. An AI tool, Claude Code, wrote every file. The build agent's instructions are in [CLAUDE.md](CLAUDE.md). This file is for reviewers.

## Start here

| What | Where |
|---|---|
| Live app (demo data loaded) | http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com |
| Slides, with the demo video | https://gunaas1993.github.io/cloud-cost-optimizer/deck/ |
| Demo video (MP4, 3 minutes) | https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4 |
| Deck files | [docs/deck/deck.pdf](docs/deck/deck.pdf), [docs/deck/deck.pptx](docs/deck/deck.pptx), source [docs/deck/deck.md](docs/deck/deck.md) |
| Submission summary | [docs/submission.md](docs/submission.md) |
| Every human prompt, with elapsed time | [prompts.md](prompts.md) |
| Requirements, design, tasks | [specs/](specs/): `01-requirements.md` has IDs; `03-tasks.md` maps each requirement group to its tasks |
| How to run it: locally, in Docker, or on AWS | [README, Quick start](README.md#quick-start). The AWS runbook, from sign-in to teardown and closing the project: [specs/04-aws-runbook.md](specs/04-aws-runbook.md) |
| The build agent's instructions | [CLAUDE.md](CLAUDE.md): project status, rules, and commands |
| History from the start | [prompts.md](prompts.md) has every human prompt, planning (Session 0) and build. [specs/05-execution-playbook.md](specs/05-execution-playbook.md) has the session plan and how it went. [docs/reviews/design-review-0.md](docs/reviews/design-review-0.md) and [docs/reviews/code-review-1.md](docs/reviews/code-review-1.md) record the agent reviews. The agent's chat replies are not kept; each task's notes and commit message record what it did. |

## Check the claims in 5 minutes

Against the live app (read-only calls):

```bash
URL=http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com
curl -s $URL/healthz                      # {"status":"ok"}
curl -s $URL/api/v1/summary               # 19 open findings, "total_monthly_waste": "416.48"
curl -s $URL/api/v1/rules                 # 11 rules with the thresholds in effect
curl -s "$URL/api/v1/findings?sort=-monthly_cost&page_size=3"
curl -s -X POST -H 'Content-Type: application/json' -d '{"finding_ids":[1,2]}' \
  $URL/api/v1/remediation-plans           # a bash script, DRY_RUN=1 by default
```

From a clone (Python 3.12 with uv, Node.js 24):

```bash
make install && make test      # backend pytest (98% coverage) and dashboard Vitest
make lint                      # Ruff, oxlint, and the TypeScript type check
cd backend && uv run pytest tests/golden -q   # the sample data gives exactly samples/EXPECTED_FINDINGS.md
```

To see detection work, upload files from [samples/](samples/) on the Data Sources page. `aws_inventory_after_fix.json` is the inventory after the remediation script ran. Uploading it resolves 4 findings as `remediated` and books 154.84 USD a month of realized savings. The inventory file format is in [docs/inventory-format.md](docs/inventory-format.md).

Requirement N1 (ingest speed and API latency): `uv run --project backend python scripts/perf_check.py`.

## Where things are

| Path | Contents |
|---|---|
| `backend/app/ingest/` | Format detection and parsers: AWS CUR legacy and 2.0, FOCUS, Azure exports, inventory JSON |
| `backend/app/rules/` | The 11 detection rules, one small class each, in a registry |
| `backend/app/pricing.py` | Billed cost first, then the bundled list prices |
| `backend/app/remediation/` | Identifier validators, CLI and SDK templates, the plan script |
| `backend/app/scanners/aws.py` | The read-only live scanner (Describe, Get, and List calls only) |
| `backend/app/api/v1/` | The REST API. OpenAPI document: [docs/openapi.json](docs/openapi.json) |
| `frontend/src/` | React dashboard, with types generated from the OpenAPI document |
| `infra/terraform/`, `scripts/deploy/` | One EC2 instance in `eu-north-1`, with a read-only instance role |
| `scripts/demo/record_demo.py` | Records the demo video against any running CCO |
| `docs/` | Architecture, live AWS demo evidence, teardown report, review record, deck |

## Rules for agents working in this repository

* **Do not run** `scripts/teardown.sh`, `make deploy`, or anything else that changes AWS. The live app is shared by every reviewer.
* On the live app, uploads and triage are fine. Do not delete the uploaded demo files. To restore the demo state, call `POST /api/v1/demo/seed`.
* Never ask for, print, or commit credentials.
* To change code, follow [CLAUDE.md](CLAUDE.md): read the specs first, write tests first, and update the spec in the same commit.
