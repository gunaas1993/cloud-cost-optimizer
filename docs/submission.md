# Submission: Andela 2026 New Hire Challenge

**Project:** Cloud Cost Optimizer & Remediation Engine (CCO): a Python, API-first service with a free database and a dashboard. It finds idle and orphaned cloud resources, prices them, and generates safe remediation commands that it never runs itself.

**Submitted by:** Gunaalan Srinivasan (the repository's git author), 11 December 2026.

**Status: ready for evaluation.** The live app stays up until the evaluation ends. Then the agent tears it down, `verify_teardown.sh` must print `CLEAN`, and the human closes the AWS project and its management account (task T10.2).

| Item | Link or value |
|---|---|
| Tagle Tag | **The Connector**, AI readiness stage Foundation Practitioner, from the [Tagle AI readiness quiz](https://tagle.ai/quiz) taken on 2026-12-10: the result page the human linked in prompt 0.15 of `prompts.md` |
| Live dashboard | [http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com](http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com): demo data loaded, uploads and the live AWS scan enabled. Runs until the evaluation ends. |
| Slides, with the demo video | [gunaas1993.github.io/cloud-cost-optimizer/deck](https://gunaas1993.github.io/cloud-cost-optimizer/deck/). Also [deck.pptx](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.pptx) (video embedded) and [deck.pdf](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.pdf) (its poster image links to the video), source [deck.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/deck/deck.md) |
| Demo video | [cco-demo.mp4](https://gunaas1993.github.io/cloud-cost-optimizer/deck/media/cco-demo.mp4), recorded on the live dashboard by `scripts/demo/record_demo.py` |
| Public GitHub repository | https://github.com/gunaas1993/cloud-cost-optimizer. Reviewer guide for people and AI agents: [AGENTS.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/AGENTS.md) |
| Prompt log | [prompts.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/prompts.md): every prompt verbatim, with time and elapsed build time |
| Cloud teardown confirmation | [teardown-report.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/teardown-report.md): after the live AWS demo, `verify_teardown.sh` printed `CLEAN` on 2026-12-11. The evaluation instance was deployed afterwards; its teardown and the project closure follow when the evaluation ends. |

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
| How to run it, and what it does | [README.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/README.md). AWS deploy, teardown, and closure: [specs/04-aws-runbook.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/specs/04-aws-runbook.md) |
| Architecture and decisions | [docs/architecture.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/architecture.md) |
| Live AWS demo: 4 findings, then the script ran, then 3 resolved and 3.78 USD a month realized | [docs/live-demo.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/live-demo.md) |
| Tests: 410 backend tests (98% coverage) on SQLite and PostgreSQL 16, 73 dashboard tests, a golden dataset, Playwright, a Docker smoke test | [README, Testing](https://github.com/gunaas1993/cloud-cost-optimizer#testing), CI on every push |
| Design review before the build (12 fixes) and code review by 4 agents after M6 (all comments resolved) | [design-review-0.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/reviews/design-review-0.md), [code-review-1.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/docs/reviews/code-review-1.md) |
| Performance (N1): 100,000 CUR rows ingested in 2.7 s; findings list p95 15 ms with 10,000 findings | `scripts/perf_check.py` |
| Spec-driven process | [specs/](https://github.com/gunaas1993/cloud-cost-optimizer/tree/main/specs) and [CLAUDE.md](https://github.com/gunaas1993/cloud-cost-optimizer/blob/main/CLAUDE.md) |

## Time

* **MVP:** reached at 1:03 elapsed. That covers milestones M0 to M5: API, rules, remediation, and dashboard.
* **Live AWS demo:** done at 2:42.
* **Public evaluation instance:** live at 3:54.
* **Docs, deck, and demo video finished:** at 4:33 elapsed. A final repository check followed (prompt 14). The timer pauses between turns; `prompts.md` records the final total when it stops.
* The goal was an MVP in 4 to 6 hours, within a 16-hour window.
