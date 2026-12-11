# Execution playbook

This file tells the human how to run the build so that it follows the challenge rules. It also holds the prompt sequence, the deck outline, and the submission checklist.

**How it went (2026-12-11).** The build followed this plan through M10, in fewer prompts than section 3 lists. The human added four requests on the way: pause the timer at the end of every turn (prompt 8), make the live scan work from Docker (prompt 10), host a public evaluation instance (prompts 11 and 12, task T10.3), and a recorded demo video with the deck on GitHub Pages (prompt 13, task T9.5). What is left is section 3's closing prompts: tear down after the evaluation, close the AWS project, and stop the timer.

## 1. How the sessions fit the rules

| Rule from the brief | How this plan follows it |
|---|---|
| Start with the exact Phase 3 prompt | The plan was for the build to run in a **new** Claude Code session, with the exact prompt in section 3 as its first message. **Change on 2026-12-10:** the human chose to continue the build in the planning session itself (build prompt 1 in `prompts.md`). That session was started outside the repository, so the project hook does not fire there. The agent logs each prompt itself by piping it into `.claude/hooks/log_prompt.py`, which applies the same format, numbering, redaction, and timer. |
| Use the same AI tool from start to finish | Claude Code writes the plan (Session 0) and the build (Session 1). No other AI tool touches the repository. |
| Never write or edit code yourself | The human edits no file, including specs, README, and `prompts.md`. Every change goes through a prompt. |
| `prompts.md` logs every prompt | A `UserPromptSubmit` hook appends each prompt automatically (in this build the agent ran the hook's script itself; see the first row). Session 0 prompts are copied in from the planning transcript. |
| Report elapsed time every turn | The hook starts the clock on the first build prompt. The agent ends each response with the output of `.claude/hooks/elapsed.py`. |

**Session 0 (planning)** is the session that wrote these specs. The brief's Pro-Tip recommends a "drafting table" for refining the architecture before agent turns. Session 0 is that drafting table, run in Claude Code itself. It writes no application code. Its prompts appear at the top of `prompts.md` under "Session 0", so the audit log is complete.

**Session 1 (build)** was planned to start with the exact prompt. The human chose to start it in the planning session instead (see the table above), so the exact Phase 3 prompt was never sent: build prompt 1 was "please start with implementation in this session only". Its three rules were already in force through `CLAUDE.md`: the human edits nothing, `prompts.md` logs every prompt, and every response ends with the elapsed time. The timer started with build prompt 1.

## 2. Before the clock starts (Human)

Finish all of these before sending the first build prompt. None of them count against the 4 to 6 hour goal.

- [ ] Tagle: register at https://tagle.ai/register, complete the Initial Quiz and the Full Assessment at https://tagle.ai/quiz, and copy your Tag summary from your profile page. (Partly done: the human shared the quiz result link in prompt 0.15, and the deck and `docs/submission.md` use the Tag shown on that page. No Full Assessment summary was given in a prompt.)
- [x] AWS: project created (new AWS experience, Free plan, `eu-north-1`), profile `cco` logged in, Agent Toolkit installed. See sections 1 to 3 of `04-aws-runbook.md`. Run `aws login --profile cco` again if 12 hours have passed.
- [x] Local tools: section 5 of `04-aws-runbook.md`. Confirm `gh auth status` shows your personal account.
- [x] Session 0 finishing step: tell the planning session to approve the plan. It then creates `.claude/settings.json`, the two hook scripts, and `prompts.md` with the Session 0 prompts. It does not create application code.
- [ ] Open a new Claude Code thread whose working directory is `/Users/gunaas/workspace/andela/cloud-cost-optimizer`. If Claude Code asks whether to trust the project hooks, allow them. (Not done: the build continued in the planning session; see section 1.)

The challenge PDF stays in `/Users/gunaas/workspace/andela/requirements/`, outside the repository. It is not published.

## 3. The first build prompt (send exactly this)

```text
Lead Architect mode: ON. We are building a Python-based, API-first Cloud Cost Optimizer & Remediation Engine using a free database and a dashboard.
Rules:
● No Manual Edits: You provide all logic and fixes. I will not edit any code.
● Audit Log: You must maintain a file named prompts.md. After every turn, update that file (or provide the text block) with the prompt I just used.
● Time-Check: Start a timer. Goal is an MVP in 4-6 hours (Max window: 16h). Report 'Elapsed Time' at the end of every response. Acknowledge and let's start.
```

The only change from the brief is the project name in place of `[INSERT PROJECT CHOICE]`.

After the first response, open `prompts.md` and check that the prompt was logged. If it was not, tell the agent: "The prompt hook did not log my prompt. Fix it." Do not fix it yourself.

## 4. Prompt sequence for the build

Send these in order. Wait for each checkpoint before sending the next. Add your own prompts whenever you need to: for bugs, questions, or changes. All of them are logged.

| # | When | Prompt |
|---|---|---|
| 2 | After the acknowledgement | `The spec for this project is in specs/ (constitution, requirements, design, tasks, AWS runbook, playbook) and CLAUDE.md. Read all of it. Reply with the plan in 10 bullets or fewer, and list anything ambiguous or anything you would change before we start. Do not write code yet.` |
| 3 | After you agree with the reply | `Execute milestone M0 from specs/03-tasks.md. Check off each task when its "Done when" check passes, commit after each task, then create the public GitHub repo and push.` |
| 4 | M0 checkpoint passed | `Execute M1. Write the parser tests first, against the generated sample files.` |
| 5 | M1 checkpoint passed | `Execute M2. The golden test must match samples/EXPECTED_FINDINGS.md exactly.` |
| 6 | M2 checkpoint passed | `Execute M3. Include every injection test case from design section 9.2.` |
| 7 | M3 checkpoint passed | `Execute M4.` |
| 8 | M4 checkpoint passed | `Execute M5. Run the dashboard against demo data, check every page in the browser, and show me the screenshots.` |
| 9 | You reviewed the screenshots | `Execute M6. AWS profile cco is logged in, region eu-north-1. After the moto tests pass, run one read-only scan against my real account.` |
| 10 | M6 checkpoint passed | `Execute M7. Write and check the teardown scripts first, then deploy with Terraform, allowing only my current IP.` |
| 11 | The dashboard loads from the public URL | `Execute M8. Seed the demo waste, then walk me through the demo sequence step by step. Tell me when to click in the dashboard.` |
| 12 | M8 checkpoint passed | `Execute M9. Build the deck from the outline in specs/05-execution-playbook.md and export it to PPTX and PDF.` |
| 13 | You reviewed the deck | `Execute M10 up to the point where I close the AWS project. Here is my Tagle Tag summary for docs/submission.md: <paste the Tag summary text>` |
| 14 | After you close the project and management account | `I closed the AWS project and management account on <date>. Finish docs/teardown-report.md and docs/submission.md, push, and stop the timer.` |

### Bug report template

```text
Bug: <what you did>
Expected: <what should happen>
Actual: <what happened>
Output: <paste the error or log text>
```

### Pausing overnight

**Change on 2026-12-11:** the human paused the build after M6 and the code review, to resume the next day. The timer now supports this: `python3 .claude/hooks/elapsed.py --pause` freezes the elapsed time, and the next logged prompt resumes it (or run `--resume`). `.claude/timer.json` lists each pause, so the committed file keeps the full record. To pick up after a pause, use the resume prompt below.

### Resume prompt (after a pause, or if the session ends early)

If the build session crashes or you must start a new one, start the new session with:

```text
Resume the build. Read CLAUDE.md and specs/03-tasks.md, check git log and prompts.md, then continue from the first unchecked task. Keep the same timer.
```

## 5. Rules for the human during the build

* Do not edit, create, rename, or delete any file in the repository. Ask the agent.
* Do not run code generators yourself (for example `npm create`). Let the agent run them.
* You may run commands the agent asks you to run, such as `aws login` or opening a URL.
* Never paste passwords, access keys, secret keys, or MFA codes into the chat.
* Answer the agent's questions in chat. Your answers are logged.
* Review each checkpoint before moving on. If something looks wrong, say so with the bug report template.

## 6. Deck outline (for task T9.3)

Target 18 slides in Marp, 16:9, with a plain theme. Use real numbers from the build, not placeholders.

| # | Slide | Content |
|---|---|---|
| 1 | Title | Product name, your name, date, your Tagle Tag |
| 2 | The problem | Idle and orphaned cloud resources. Why a billing export alone cannot say a disk is unattached. |
| 3 | What CCO does | Four steps: ingest, detect, put a price on it, generate the fix |
| 4 | Architecture | The diagram from design section 1 |
| 5 | User journeys | The journey map from design section 2.1, plus the J5 product-view diagram (remove waste and confirm savings) |
| 6 | How a request flows | The module map from design section 5.2 and the J2 solution sequence from design section 12.2 (upload to database to dashboard) |
| 7 | Data in | Four billing formats, inventory JSON, live scan. One normalized schema. Resource keys. |
| 8 | Detection rules | The rules table with confidence and data needs |
| 9 | Cost | Billing-based cost compared with list-price estimates. Severity bands. Realized savings. |
| 10 | Safety model | Read-only role, never execute, identifier validation and quoting, dry run by default, precheck before each change, backup before delete, the injection tests. Show the generated script for finding 42 from design section 18.7. |
| 11 | API first | Endpoint table, OpenAPI docs screenshot, generated TypeScript client, contract drift check in CI |
| 12 | Dashboard (1) | Overview screenshot |
| 13 | Dashboard (2) | Findings drawer with remediation tabs |
| 14 | Live AWS demo | Before and after screenshots: 4 findings, script run, 3 resolved, and the backup snapshot shown as a new finding |
| 15 | Quality | Test count, coverage, golden dataset, CI badge |
| 16 | Built with AI | Spec-driven process, constitution, prompt hook, number of prompts, bugs fixed by prompting, what worked and what did not |
| 17 | Timeline and cost | Elapsed time per milestone compared with the budget. Total AWS spend. Teardown verified, AWS project and management account closed. |
| 18 | Limitations and next steps | Pull CUR from S3, Azure live scan, scheduled scans, Slack alerts, rightsizing |

## 7. Submission checklist

| Item | Where it comes from |
|---|---|
| Tagle Tag summary | You paste it in prompt 13. The agent writes it to `docs/submission.md`. |
| Public GitHub repository link | Created in T0.5 |
| `prompts.md` | Repository root, kept by the hook and checked in T9.4 |
| AI-generated deck | `docs/deck/deck.pptx`, `docs/deck/deck.pdf`, and the source `docs/deck/deck.md` |
| Cloud teardown confirmation | `docs/teardown-report.md` with the verify script output and the project and management account closure dates |
