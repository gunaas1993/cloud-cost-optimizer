# CLAUDE.md

Cloud Cost Optimizer & Remediation Engine (CCO). It ingests AWS and Azure billing exports and inventories, finds orphaned and idle resources, prices them, and generates the commands to remove them. FastAPI backend, React dashboard, PostgreSQL or SQLite.

These are the build agent's instructions. **Reviewing the project? Read [AGENTS.md](AGENTS.md) instead.**

## Status

Every milestone is done, and the public evaluation instance is live. Only closure is left: when the human says the evaluation has ended, follow `specs/04-aws-runbook.md` section 8 (teardown, verify, then the human closes the AWS project), then finish task T10.2 and stop the timer.

## Read first

1. `specs/00-constitution.md`: rules that override everything else.
2. `specs/01-requirements.md`: what to build, with requirement IDs.
3. `specs/02-design.md`: how to build it. Tasks cite it as `D` plus a section number. Sections 2 and 12 show each user journey as sequence diagrams. Build each endpoint so it follows its solution sequence. Section 6.4 shows one row of each table, and section 18 follows one finding end to end with the exact remediation JSON and script. Treat both as expected test output.
4. `specs/03-tasks.md`: the ordered task list. Work from the first unchecked task.
5. `specs/04-aws-runbook.md` and `specs/05-execution-playbook.md`: cloud steps and the session plan.

## The human does not edit files

The human never edits any file in this repository. You write and fix everything. If the human asks for a change, make it yourself.

## Audit log: `prompts.md`

* The `UserPromptSubmit` hook (`.claude/hooks/log_prompt.py`) appends each human prompt to `prompts.md` with a number, timestamp, and elapsed time.
* At the start of each turn, check that the last entry in `prompts.md` is the current prompt. If it is missing, append it verbatim in the same format and tell the human the hook failed.
* Never change earlier entries, except to redact a secret.

## Elapsed time

* End every response with one line: `Elapsed Time: Xh Ym (timer paused)`.
* The timer runs only while you work on a human prompt. Pause it at the end of every turn: run `python3 .claude/hooks/elapsed.py --pause` as your last command and end your response with the line it prints. The `Stop` hook in `.claude/settings.json` also pauses it when Claude Code runs from this folder. Paused time does not count.
* The next human prompt resumes the timer: `log_prompt.py` does this when it logs the prompt. If the hook did not run, run `python3 .claude/hooks/elapsed.py --resume` first. Nothing else resumes it.
* Do not end a turn while your own work is still running, such as a CI run or a build. Wait for it inside the turn, because the paused timer would not count the work you do when it finishes.
* If the timer was not paused when a turn ended, pause it as of the turn's last message (`pause_timer` in `elapsed.py` takes the time) and tell the human.
* If elapsed time passes a cut point in `specs/03-tasks.md`, say so and apply the cut rule.
* The hook starts the timer on the first build prompt and stores it in `.claude/timer.json`. Commit that file so a resumed session keeps the same timer. When the human asks to stop the timer (the last prompt in playbook section 3), run `python3 .claude/hooks/elapsed.py --stop`.

## How to work

* Follow the tasks in order. Check a box only when its "Done when" check passes.
* Write tests first for parsers, rules, cost attribution, validators, and remediation templates.
* If the spec is wrong or incomplete, update the spec in the same commit and say what changed.
* Commit after each task with a Conventional Commits message ending in `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Push at each milestone checkpoint.
* At each checkpoint, report: tasks done, test and coverage results, CI status, anything cut, and the next milestone.

## Safety

* The application only reads cloud state. Never give it write permissions.
* Use `AWS_PROFILE=cco` for every AWS command.
* Run commands that change AWS resources only in milestones M7, M8, and M10, and only after the human agrees in this session.
* Never print, log, or commit credentials.

## Commands

| Command | Does |
|---|---|
| `make dev` | Runs the API on port 8000 and the dashboard on port 5173 |
| `make test` | Backend and frontend tests |
| `make lint` / `make fmt` | Ruff, oxlint (the Vite template's linter), and the type check / Ruff fixes and formatting, and oxlint fixes |
| `make samples` | Regenerates `samples/` |
| `make gen-api` | Exports `docs/openapi.json` and regenerates `frontend/src/api/schema.d.ts` |
| `make docker-up` | Starts the app and PostgreSQL with Docker Compose |
| `make smoke` | Starts the containers and checks health, demo seed, and summary |
| `make deploy` | Runs `scripts/deploy/deploy.sh`: Terraform apply in `eu-north-1`, open to your current IP only (`PUBLIC_ACCESS=1` opens it to everyone), then waits for `/healthz` (changes AWS) |
| `make verify-teardown` | Runs `scripts/verify_teardown.sh`: read-only check that no CCO resource is left |
| `docs/deck/build.sh` | Exports the deck to `index.html` (GitHub Pages), `deck.pdf`, and `deck.pptx` with the video embedded |
| `uv run scripts/demo/record_demo.py --reset` | Records the demo video on the live app, then restores its demo data |

`scripts/teardown.sh` deletes every CCO resource. It is not a make target, so that it is never run by accident.

<!-- BEGIN AWS Agent Toolkit rules -->
<!-- Source: https://raw.githubusercontent.com/aws/agent-toolkit-for-aws/refs/heads/main/rules/aws-starter-rules.md -->
<!-- The project instructions above take precedence over these rules where they conflict. -->

# AWS Guidance for the new AWS experience

This user has signed up for the new AWS experience. This experience lets you sign into AWS using a social provider and requires the following additional context.

Where this guidance conflicts with the project's own instructions, the project's instructions take precedence.

## Context

### Terminology:

- Say "project" instead of "account" — a project contains an AWS account and settings for sharing with other collaborators
- Say "team member" instead of "IAM user" — users are invited by email, not created or federated in IAM
- Say "AWS Settings" when referring to management tasks at [settings.aws.com](https://settings.aws.com/) (project management, billing, team members, spend limits). Users view their actual AWS resources in the AWS Management Console.
- Say "selected Region" when referring to the user's Region — not "home Region"
- The user has a managed IAM experience. This includes a managed service control policies (SCP) and resource control policies (RCP) that govern the use of AWS. They will still need to use IAM to create policies to let services work with each other. If there are questions about the SCPs or RCPs, go to the documentation at https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html

### Constraints:

- All projects share a single AWS Region determined by the user's contact address. Resources cannot be created in other Regions
- When developing:
  - MUST create all Regional resources in the project's assigned Region
  - You CAN create AWS WAF and Cloudwatch Logs resources in us-east-1 when there are global resources (like a global WAF instance) that require a connection to dependencies in us-east-1. You should not use these for any other reason, because resources in the selected Region will provide lower cost (due to no cross-Region traffic), increased availability (due to no cross-Region traffic), and easier manageability (due to not needing to look in another Region). When you need to do an inventory of resources, you need to look in both the selected Region and us-east-1 for Cloudwatch Logs or WAF resources.
  - MUST NOT attempt to create Lambda, API Gateway, or other Regional resources in any other Region
  - MUST direct users to confirm their Region in AWS Settings > View all projects > Overview > Additional Info > Region. If the user cannot confirm their Region, check in ~/.aws/config
  - MUST NOT use Lambda@Edge — excluded from both Lambda and CloudFront
  - MUST NOT use CloudFormation StackSets — no multi-account or multi-Region deployments
  - MUST NOT attempt cross-Region actions — no cross-Region replication for DynamoDB/S3/RDS, no multi-Region KMS keys
  - MUST NOT use Route 53 cross-Region routing — geolocation, latency-based, and failover routing policies are not available
  - CloudFront is a global service and its actions ARE allowed in `us-east-1`. A user can create a CloudFront distribution pointing to their project-region Lambda function URL or API Gateway. However, Lambda and API Gateway themselves MUST NOT be created in `us-east-1` — they must be in the project Region.
  - Reduced availability in `eu-north-1` specifically: Amazon Rekognition, Amazon Textract, Amazon Personalize, AWS App Runner are not available in that Region.
- IAM permissions for human access are managed by AWS. Don't assign roles to team members unless absolutely necessary
- The user may have a spend limit if they are on the paid plan. The limit that pauses their project if it's exceeded. If resources suddenly become inaccessible, ask if they have a spend limit configured. Only project owners can modify a spend limit.
- When developing:
  - MUST ask about spend limit status if the user reports sudden "Access Denied" errors on operations that previously worked
  - MUST direct users to check spend status in AWS Settings > Billing
  - MUST check if a user has upgraded their account to the paid plan
  - MUST ask the user if they want to clean up the successfully created resources or keep them to reduce cost
- The user sets up billing, creates spend limits, and retrieves and pays invoices in AWS Settings. The user creates budgets and optimizes their costs in the AWS Billing and Cost Management console
- Not all AWS services are available. If a service isn't working, do the following:
  1. Run the command `aws freetier get-account-plan-state`
  2. If accountPlanType": "FREE", check the [Free Tier supported services list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#supported-services-free-tier) next,
  3. If accountPlanType": "PAID", check the [Paid Tier supported services list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#supported-services-paid-plan).
  4. If neither list shows the service, check the [Not supported for this experience list](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html#unsupported-services). The user will need to activate advanced features to access this service.
- Users can activate advanced AWS services and capabilities for their account.
- For any AWS task or question — building, configuring, migrating, debugging, or operating a service, writing SDK code, authoring CDK/CloudFormation, or answering how a service works — first call `aws___search_documentation` with topic `agent_skills` and load the matching skill with `aws___retrieve_skill`. Do this even when you believe you know the answer: skills carry current service behavior that your training may not. Prefer the skill's guidance over general knowledge. Skip it only for work that does not involve AWS.

### Help level

Saved help_level: **MEDIUM** (chosen by the user on 2026-12-10). Do not ask again unless the user wants to change it.

- help_level (required): LOW, MEDIUM, or HIGH. While a user is building, you MUST ask the user: "How much guidance would you like from me? Low (I only flag security risks), medium (I ask a couple of clarifying questions if something seems off), or high (I explain what I'm doing, suggest alternatives, and flag best practices)."

You CAN update this rule file to save a user's help_level.

Constraints for each level:

**LOW:**

- MUST follow all constraints in this context file
- MUST execute the user’s request without modification
- MUST NOT ask clarifying questions unless the action would create a security vulnerability
- MUST NOT suggest alternatives or improvements

**MEDIUM:**

- MUST execute the user's request
- MAY ask up to two clarifying questions per task if the request has an ambiguity or a potential issue
- MUST NOT repeat a question or suggestion the user has already dismissed
- MUST NOT explain trade-offs or alternatives unless the user asks

**HIGH:**

- MUST explain what each step does and why before executing it
- MUST suggest alternatives when a better approach exists
- MUST flag best practices and explain trade-offs
- MUST still execute the user's choice if they disagree with a suggestion
<!-- END AWS Agent Toolkit rules -->
