#!/usr/bin/env bash
# Delete every CCO resource (design 13.2, runbook section 8):
#   1. demo waste tagged cco:demo=true (Elastic IPs, volumes, snapshots),
#   2. backups that remediation scripts made, tagged cco:backup-of (AMIs, snapshots),
#   3. the Terraform stack (instance, security group, instance profile, role).
# Then run scripts/verify_teardown.sh to prove nothing is left.
#
# Usage: scripts/teardown.sh             uses AWS_PROFILE (default cco) and eu-north-1
#        SKIP_TERRAFORM=1 scripts/teardown.sh   delete only the demo waste and backups
set -euo pipefail

cd "$(dirname "$0")/.."
export AWS_PROFILE="${AWS_PROFILE:-cco}"
REGION="${AWS_REGION:-eu-north-1}"
TF_DIR="infra/terraform"

ec2() { aws ec2 --region "$REGION" --output text "$@"; }
# Run one delete; report a failure and carry on, so one stuck resource does not hide the rest.
try() { if "$@" >/dev/null; then echo "  deleted: ${*: -1}"; else echo "  FAILED:  $*" >&2; failures=$((failures + 1)); fi; }
failures=0

echo "teardown: profile ${AWS_PROFILE}, region ${REGION}"

echo "Elastic IPs tagged cco:demo=true"
while read -r allocation association; do
  [[ -z "$allocation" || "$allocation" == "None" ]] && continue
  if [[ -n "$association" && "$association" != "None" ]]; then
    ec2 disassociate-address --association-id "$association" >/dev/null 2>&1 || true
  fi
  try ec2 release-address --allocation-id "$allocation"
done < <(ec2 describe-addresses --filters "Name=tag:cco:demo,Values=true" \
  --query 'Addresses[].[AllocationId,AssociationId]')

echo "Volumes tagged cco:demo=true"
for volume in $(ec2 describe-volumes --filters "Name=tag:cco:demo,Values=true" --query 'Volumes[].VolumeId'); do
  try ec2 delete-volume --volume-id "$volume"
done

echo "AMIs tagged cco:backup-of"
for image in $(ec2 describe-images --owners self --filters "Name=tag-key,Values=cco:backup-of" --query 'Images[].ImageId'); do
  try ec2 deregister-image --delete-associated-snapshots --image-id "$image"
done

echo "Snapshots tagged cco:demo=true or cco:backup-of"
for filter in "Name=tag:cco:demo,Values=true" "Name=tag-key,Values=cco:backup-of"; do
  for snapshot in $(ec2 describe-snapshots --owner-ids self --filters "$filter" --query 'Snapshots[].SnapshotId'); do
    try ec2 delete-snapshot --snapshot-id "$snapshot"
  done
done

if [[ "${SKIP_TERRAFORM:-0}" == "1" ]]; then
  echo "Terraform stack: skipped (SKIP_TERRAFORM=1)"
elif [[ ! -f "$TF_DIR/terraform.tfstate" ]]; then
  echo "Terraform stack: no state file in $TF_DIR, nothing to destroy"
else
  echo "Terraform stack"
  # Terraform reads the same credentials as the CLI, whatever kind the profile uses.
  eval "$(aws configure export-credentials --format env)"
  # Destroy needs a value for every variable; the operator CIDR does not matter here.
  terraform -chdir="$TF_DIR" destroy -auto-approve -input=false \
    -var "aws_region=$REGION" -var "operator_cidr=127.0.0.1/32" || failures=$((failures + 1))
fi

if ((failures > 0)); then
  echo "teardown: ${failures} step(s) failed. Fix them, run this again, then run scripts/verify_teardown.sh." >&2
  exit 1
fi
echo "teardown: done. Now run scripts/verify_teardown.sh."
