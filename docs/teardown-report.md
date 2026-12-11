# Teardown report

This report is the cloud teardown confirmation for the submission (tasks T10.1 and T10.2, runbook section 8). It contains no account ID or email address.

## T10.1: delete and verify (2026-12-11)

The live demo ended at 12:19 UTC, and teardown started right after it, at 12:20 UTC. The AWS resources existed for about 11 minutes. The instance ran from 12:09:42 to about 12:21, and the demo waste from 12:12 to 12:18.

### `scripts/teardown.sh`

Exit code 0. Terraform's plan details are trimmed; every delete line is kept.

```text
$ AWS_PROFILE=cco scripts/teardown.sh
teardown: profile cco, region eu-north-1
Elastic IPs tagged cco:demo=true
Volumes tagged cco:demo=true
AMIs tagged cco:backup-of
Snapshots tagged cco:demo=true or cco:backup-of
  deleted: snap-0e07faa10adbf5bb0
Terraform stack
Plan: 0 to add, 0 to change, 6 to destroy.
aws_iam_role_policy.scanner_readonly: Destroying... [id=cco-app-instance:cco-scanner-readonly]
aws_iam_role_policy_attachment.ssm_core: Destroying... [id=cco-app-instance/arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore]
aws_instance.app: Destroying... [id=i-0a21d469a23d6bb45]
aws_iam_role_policy_attachment.ssm_core: Destruction complete after 1s
aws_iam_role_policy.scanner_readonly: Destruction complete after 1s
aws_instance.app: Destruction complete after 30s
aws_iam_instance_profile.app: Destroying... [id=cco-app-instance]
aws_security_group.app: Destroying... [id=sg-01dab4cff4804aed1]
aws_iam_instance_profile.app: Destruction complete after 1s
aws_iam_role.app: Destroying... [id=cco-app-instance]
aws_security_group.app: Destruction complete after 1s
aws_iam_role.app: Destruction complete after 0s
Destroy complete! Resources: 6 destroyed.
teardown: done. Now run scripts/verify_teardown.sh.
```

The demo remediation script had already deleted the three demo resources (see [live-demo.md](live-demo.md)). Teardown deleted the backup snapshot that script made, then the 6 Terraform resources: the instance (its root volume went with it), the security group, the instance profile, the role, and the role's two policies.

### `scripts/verify_teardown.sh`

Exit code 0.

```text
$ AWS_PROFILE=cco scripts/verify_teardown.sh
verify_teardown: 2026-12-11T12:21:06Z, profile cco
eu-north-1  instances (not terminated)         0
eu-north-1  volumes                            0
eu-north-1  snapshots owned by the project     0
eu-north-1  AMIs owned by the project          0
eu-north-1  Elastic IPs                        0
eu-north-1  NAT gateways                       0
eu-north-1  load balancers (ALB, NLB, GWLB)    0
eu-north-1  load balancers (Classic)           0
eu-north-1  security groups other than default 0
us-east-1   instances (not terminated)         0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   volumes                            0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   snapshots owned by the project     0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   AMIs owned by the project          0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   Elastic IPs                        0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   NAT gateways                       0 (denied by the project Region policy: UnauthorizedOperation)
us-east-1   load balancers (ALB, NLB, GWLB)    0 (denied by the project Region policy: AccessDenied)
us-east-1   load balancers (Classic)           0 (denied by the project Region policy: AccessDenied)
us-east-1   security groups other than default 0 (denied by the project Region policy: UnauthorizedOperation)
global      IAM roles named cco*               0
global      IAM instance profiles named cco*   0
CLEAN
```

Every call in `us-east-1` is denied by an explicit deny in the project's service control policy. The new AWS experience allows Regional resources only in the selected Region, so nothing can exist in `us-east-1`. The script reports those denials as clean, and would fail on any other error.

### Cost

About 11 minutes of a t3.small with a public IPv4 address and a 20 GB gp3 volume, an Elastic IP for 6 minutes, and 1 GB volumes and snapshots for minutes. The estimate is under 0.02 USD, paid from the Free plan credits (design 13: about 0.03 USD per hour while deployed).

## After T10.1: the evaluation instance

On 2026-12-11 the human asked (prompts 11 and 12) for a hosted dashboard that evaluators can open by URL. `PUBLIC_ACCESS=1 scripts/deploy/deploy.sh` deployed it to http://ec2-13-48-250-81.eu-north-1.compute.amazonaws.com, open to everyone, with the live scan on. It costs about 0.70 USD a day from Free plan credits. When the evaluation ends, the agent runs `scripts/teardown.sh` and `scripts/verify_teardown.sh` again and adds the output here.

## T10.2: close the AWS project and management account

**Pending until the evaluation ends: the human does this in AWS Settings** (runbook section 8, steps 3 to 5):

1. In the Billing and Cost Management console, check that no running charges remain.
2. Run `aws logout --profile cco`.
3. In AWS Settings, open the project and choose **Close project**. Then close the management account. Keep the confirmation emails.

| Item | Date |
|---|---|
| AWS project closed | pending |
| Management account closed | pending |
