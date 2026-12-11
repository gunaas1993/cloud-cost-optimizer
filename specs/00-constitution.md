# Constitution: Cloud Cost Optimizer & Remediation Engine

These principles bind every task in `03-tasks.md`. If a task conflicts with a principle, the principle wins. Change a principle only through a prompt that the human sends, and record the reason in this file.

## 1. AI writes everything

1. The AI agent (Claude Code) writes and edits all code, configuration, tests, scripts, and documentation.
2. The human never edits a file in this repository. The human runs commands, makes decisions, and reports bugs in chat.
3. The same AI tool (Claude Code) is used from the first prompt to the last.
4. `prompts.md` records every human prompt verbatim, with a timestamp and the elapsed time. A `UserPromptSubmit` hook appends each prompt automatically.
5. Every response ends with a line in this form: `Elapsed Time: Xh Ym`.

## 2. The spec is the source of truth

1. Change the spec first, then the code. If implementation shows that the spec is wrong, update the spec in the same commit and say so in the response.
2. Every task references one or more requirement IDs (for example `R3.2`).
3. Every acceptance criterion has at least one automated test, or a manual check written in `03-tasks.md`.
4. Mark a task done in `03-tasks.md` only when its "Done when" check passes.
5. The diagrams in `02-design.md` (user journeys in section 2, module map in section 5.2, flows in sections 7 to 9, solution sequences in section 12) describe the real code. So do the sample records in section 6.4 and the worked example in section 18, including its script. When a change alters a flow, a row, or a generated command, update the design in the same commit.

## 3. API first

1. The REST API is the product. The dashboard is one client of that API.
2. The dashboard calls only the public `/api/v1` endpoints. It never reads the database or calls internal Python functions.
3. FastAPI generates the OpenAPI 3.1 contract. The dashboard's TypeScript types are generated from that contract. CI fails if the committed types do not match the contract.

## 4. Safety: read-only, never execute

1. The application uses read-only cloud permissions. Its IAM policy contains only `Describe*`, `List*`, and `Get*` actions.
2. The application generates remediation commands. It never runs them.
3. Every identifier that goes into a generated command must match a strict per-type pattern. The generator also shell-quotes every value. If an identifier fails validation, the generator refuses to produce commands for that finding.
4. Generated scripts default to dry-run mode and ask for confirmation before each destructive action.
5. Uploaded files are untrusted input. Enforce size limits, validate every row, and never evaluate file content as code.

## 5. Tests come first for core logic

1. Write failing tests before implementation for parsers, rules, cost attribution, validators, and remediation templates.
2. A deterministic sample dataset produces a documented, exact set of findings. The "golden test" asserts that exact set.
3. Backend line coverage stays at or above 80%. The `rules/`, `ingest/`, and `remediation/` packages stay at or above 90%.
4. CI must pass before a milestone is marked done.

## 6. Cost discipline

1. Use only AWS Free plan eligible resources. The target total cloud spend for the build and demo is under USD 2. The public evaluation instance (prompt 12) adds about USD 0.70 a day from Free plan credits while evaluators need it.
2. Terraform tags every cloud resource with `project=cco`. Demo waste resources also get `cco:demo=true`.
3. A teardown script and a verification script exist before the first `terraform apply`.
4. Delete all cloud resources, then close the AWS project and its management account, after the demo evidence is captured and the evaluation ends. (Changed during the build, prompt 12: the evaluation instance stays up until evaluators are done.)
5. Create every Regional resource in the project's selected Region, `eu-north-1`. The project blocks other Regions.

## 7. Keep it small

1. Build the smallest thing that meets the acceptance criteria.
2. Do not add a layer, library, or abstraction that no current requirement needs.
3. Use the priority labels in `03-tasks.md`. When time runs short, cut P2 work first, then P1. Never cut P0.

## 8. Secrets

1. No secret enters the repository, `prompts.md`, a commit message, or a chat message.
2. Local AWS access uses `aws login` (short-lived credentials). The deployed instance uses an instance role. No long-lived access keys.
3. The prompt-logging hook redacts strings that match AWS access key and secret key patterns.

## 9. Commits

1. Commit after each task with a Conventional Commits message, for example `feat(rules): add unattached EBS volume rule`.
2. Push at the end of each milestone.
3. End every commit message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
