# Submission: Andela 2026 New Hire Challenge

**Project:** Cloud Cost Optimizer & Remediation Engine (CCO): a Python, API-first service with a free database and a dashboard. It finds idle and orphaned cloud resources, prices them, and generates safe remediation commands that it never runs itself.

**Status: draft.** Two items wait for the human. Each is marked _pending_ below:
- the Tagle Tag summary;
- the teardown of the live dashboard and the closure of the AWS project and management account, after the evaluation.

| Item | Link or value |
|---|---|
| Tagle Tag summary | _pending: the human pastes it in chat, and the agent adds it here and to the deck's title slide_ |
| Live dashboard | [http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com](http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com): demo data loaded, uploads and the live AWS scan enabled. Runs until the evaluation ends. |
| Public GitHub repository | https://github.com/gunaas1993/cloud-cost-optimizer |
| Prompt log | [prompts.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/prompts.md): every prompt verbatim, with time and elapsed build time |
| AI-generated deck | [deck.pdf](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.pdf), [deck.pptx](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.pptx), source [deck.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.md) |
| Cloud teardown confirmation | [teardown-report.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/teardown-report.md): after the demo, `verify_teardown.sh` printed `CLEAN` on 2026-12-11. The live dashboard was then deployed for evaluators. Its teardown and the AWS project closure follow when the evaluation ends. |

## What was built

* **API:** FastAPI on Python 3.12 under `/api/v1`, with OpenAPI docs. It ingests AWS CUR (legacy and 2.0), FOCUS, and Azure cost exports, inventory files, and a read-only live AWS scan.
* **Detection:** 11 rules, 7 for AWS and 4 for Azure, with a finding lifecycle across runs.
* **Cost:** billed cost first, then list-price estimates, with realized savings.
* **Remediation:** CLI and SDK commands, plus a dry-run-by-default bash script.
* **Dashboard:** React and TypeScript, using a client generated from the OpenAPI contract.
* **Database:** SQLite by default, PostgreSQL 16 in Docker.
* **Deploy:** Terraform deploys to one EC2 instance in `eu-north-1`. It is reachable from the operator's IP only, or from everyone for the evaluation instance. The instance uses a read-only role. Teardown and verify scripts exist.

## Evidence

| Evidence | Where |
|---|---|
| How to run it, and what it does | [README.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/README.md) |
| Architecture and decisions | [docs/architecture.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/architecture.md) |
| Live AWS demo: 4 findings, then the script ran, then 3 resolved and 3.78 USD a month realized | [docs/live-demo.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/live-demo.md) |
| Tests: 408 backend tests (98% coverage) on SQLite and PostgreSQL 16, 72 dashboard tests, a golden dataset, Playwright, a Docker smoke test | [README, Testing](https://github.com/gunaas1993/cloud-cost-optimizer#testing), CI on every push |
| Code review by 4 agents, all comments resolved | [docs/reviews/code-review-1.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/reviews/code-review-1.md) |
| Spec-driven process | [specs/](https://github.com/gunaas1993/cloud-cost-optimizer/tree/main/specs) and [CLAUDE.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/CLAUDE.md) |

## Time

* **MVP:** reached at 1:03 elapsed. That covers milestones M0 to M5: API, rules, remediation, and dashboard.
* **Live AWS demo:** done at 2:42.
* **Total elapsed:** _recorded when the timer stops_.
* The goal was an MVP in 4 to 6 hours, within a 16-hour window.
