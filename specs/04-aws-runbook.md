# AWS runbook

The human does the steps marked **Human** in a browser or terminal. The AI agent does the steps marked **Agent**. Never paste a password, secret key, or MFA code into the chat.

## 1. The AWS project (done on 2026-12-10)

The human signed up for the **new AWS experience** with a social provider and created a **project**.

| Fact | Value |
|---|---|
| Experience | New AWS experience. Management happens in AWS Settings at https://settings.aws.com/. |
| Plan | Free plan, active, USD 100 credits. The plan expires on 2027-06-10. |
| Selected Region | `eu-north-1` (Stockholm). The project's service control policies block Regional resources in every other Region. |
| CLI profile | `cco`, Region `eu-north-1` |
| CLI identity | `aws login` assumes the project's `AccountFullAccessRole` |

Rules that follow from the new AWS experience (full text in the AWS block of `CLAUDE.md`):

* Create every Regional resource in `eu-north-1`. The only exceptions are CloudWatch Logs and WAF resources that a global resource needs in `us-east-1`. CCO needs neither.
* AWS manages human access. Do not create IAM users or assign roles to team members. IAM roles for services (such as the EC2 instance role) are allowed.
* App Runner, Rekognition, Textract, and Personalize are not available in `eu-north-1`. CCO uses none of them.
* If a call that used to work starts returning AccessDenied, check the plan with `aws freetier get-account-plan-state --profile cco`, and check spend status in AWS Settings, Billing.

## 2. CLI access (done on 2026-12-10)

```bash
aws configure set region eu-north-1 --profile cco
aws login --region eu-north-1 --profile cco    # browser sign-in
aws sts get-caller-identity --profile cco
```

Credentials are valid for 12 hours. They can be renewed for 90 days without signing in through the browser again. When they expire, run `aws login --profile cco` again.

Tell the agent only: "AWS profile `cco` is logged in." The agent does not need the account ID, keys, or passwords.

## 3. AWS Agent Toolkit (done on 2026-12-10)

`aws configure agent-toolkit` installed 28 AWS skills and the `aws-mcp` server for Claude Code, Codex, and Cursor. Each `aws-mcp` entry sets `AWS_MCP_PROXY_PROFILES=cco`. The Agent Toolkit service itself runs in `us-east-1`. That does not affect where CCO resources go.

The new-experience AWS rules are in `CLAUDE.md` between the `BEGIN AWS Agent Toolkit rules` and `END AWS Agent Toolkit rules` markers. The saved help level is Medium. The project's own instructions take precedence over those rules.

The AWS MCP tools (`aws___search_documentation`, `aws___retrieve_skill`) load only in a new Claude Code session.

## 4. Optional cost alert (Human)

In the AWS Billing and Cost Management console, create a monthly cost budget of USD 5 with an email alert at 50%. Spend limits exist only on the paid plan and are set in AWS Settings.

## 5. Local tools (Human, before the clock starts)

`uv` is already installed. The rest:

```bash
brew install shellcheck
brew install --cask session-manager-plugin   # optional, for aws ssm start-session
tfenv install latest && tfenv use latest      # Terraform has no version selected yet
nvm install --lts && nvm use --lts             # Node LTS for the dashboard
docker info                                    # Docker must be running
gh auth login                                  # personal GitHub account, HTTPS, browser
```

Use the personal GitHub account that should own the public repository.

## 6. Deploy (Agent, milestone M7)

```bash
AWS_PROFILE=cco scripts/deploy/deploy.sh                  # open to your IP only
PUBLIC_ACCESS=1 AWS_PROFILE=cco scripts/deploy/deploy.sh  # the evaluation instance, open to everyone
```

The script runs the equivalent of:

```bash
export AWS_PROFILE=cco
cd infra/terraform
terraform init
terraform apply \
  -var "aws_region=eu-north-1" \
  -var "operator_cidr=$(curl -s https://checkip.amazonaws.com)/32" \
  -var "git_repo_url=https://github.com/gunaas1993/cloud-cost-optimizer.git" \
  -var "git_ref=main" \
  -var "public_access=false"   # true with PUBLIC_ACCESS=1
```

Then it waits until `curl <app_url>/healthz` returns `ok`. `app_url` is the Elastic IP's public DNS name, so it stays the same across a stop and start. The first boot takes about 5 minutes because the instance builds the image. To ship a new commit without replacing the instance, run `scripts/deploy/redeploy.sh`. It needs SSM Run Command, which returns `AccessDenied` in this AWS project, so here redeploy with `terraform apply -replace=aws_instance.app` instead.

If your IP address changes (for example, a different network), run `terraform apply` again with the new `operator_cidr`.

## 7. Live demo (Agent and Human, milestone M8)

Deploy with `LIVE_DEMO_THRESHOLDS=1`, so the rules count minutes-old demo resources (assumption A4).

1. **Agent:** run `scripts/demo/seed_waste.sh`.
2. **Human:** open the dashboard, go to Data Sources, and start an AWS scan of `eu-north-1`.
3. **Agent:** confirm 4 findings: one unattached volume, one idle Elastic IP, one orphaned snapshot, and the idle CCO instance.
4. **Human:** select the 3 demo findings and click "Download script".
5. **Agent:** run the script with `DRY_RUN=1` using profile `cco`. **Human:** run `DRY_RUN=0 AWS_PROFILE=cco bash remediation-plan.sh` in your own terminal and answer `y` at each prompt. (On 2026-12-11 the human approved in prompt 7 that the agent run it and answer `y`; see `docs/live-demo.md`.)
6. **Human:** scan again. The 3 findings show `resolved`, and realized savings are above 0.
7. **Agent:** capture screenshots and write `docs/live-demo.md`.

## 8. Teardown and closing the project (milestone M10)

Do this when the evaluation ends. (Changed during the build, prompt 12: a public instance stays up for evaluators. The first teardown, right after the demo, is in `docs/teardown-report.md`.)

Run the teardown from the machine that deployed: Terraform state is local (`infra/terraform/terraform.tfstate`, not committed). Without it, `teardown.sh` skips the stack, and `verify_teardown.sh` lists the instance and Elastic IP that are left; delete those by the tag `project=cco`, then verify again.

1. **Agent:** `scripts/teardown.sh`. It deletes any resource tagged `cco:demo=true`, deletes the backup snapshots that the demo remediation script created (tagged `cco:backup-of`), and runs `terraform destroy`.
2. **Agent:** `scripts/verify_teardown.sh`. It checks `eu-north-1` and `us-east-1`. It must print `CLEAN` and exit 0. Save the output to `docs/teardown-report.md`.
3. **Human:** in the Billing and Cost Management console, check that no running charges remain. Delete the budget from step 4 if you created one.
4. **Human:** run `aws logout --profile cco`.
5. **Human:** in AWS Settings, open the project and choose **Close project**. Then close the management account. Keep the confirmation emails.
   * AWS documents this order: close all projects first, then the management account.
   * For 90 days after closing (the post-closure period) you can still reopen them. After that, AWS closes them permanently.
   * Deleting the AWS Builder ID is optional, and only possible after the management account is closed.
6. **Agent:** add the closure date to `docs/teardown-report.md`. Do not include the account ID or email address.

References: [Close a project in AWS Settings](https://docs.aws.amazon.com/accounts/latest/reference/close-project.html), [Close your account in AWS Settings](https://docs.aws.amazon.com/accounts/latest/reference/close-account-new-experience.html).

## 9. Cost estimate

The rates are us-east-1 list prices. Rates in eu-north-1 are similar. Check the EC2 pricing page for exact figures.

| Item | Rate | Expected use | Cost |
|---|---|---|---|
| t3.small instance | about 0.021 USD per hour | up to 24 hours | about 0.50 USD |
| Public IPv4 for the instance | 0.005 USD per hour | up to 24 hours | 0.12 USD |
| 20 GB gp3 root volume | about 0.08 USD per GB-month | 1 day | about 0.05 USD |
| Demo Elastic IP | 0.005 USD per hour | about 1 hour | 0.01 USD |
| Demo volume and snapshot | 1 GB each | about 1 hour | under 0.01 USD |
| **Total for the demo** | | | **under 1 USD, paid from credits** |
| Public evaluation instance: t3.small, Elastic IP, 20 GB gp3 | about 0.03 USD per hour | until the evaluation ends | about 0.70 USD per day, 21 USD per 30 days, paid from credits |
