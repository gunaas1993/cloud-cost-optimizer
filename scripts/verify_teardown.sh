#!/usr/bin/env bash
# Prove that no CCO resource is left (task T7.2, runbook section 8). Read-only.
# Checks eu-north-1 and us-east-1 for instances, volumes, snapshots and AMIs owned by
# the project, Elastic IPs, NAT gateways, load balancers, and security groups other than
# `default`; and IAM roles and instance profiles whose names start with `cco`.
# Prints one line per check, then CLEAN and exits 0, or LEFT OVER and exits 1.
#
# The project's service control policy denies every Regional action outside its selected
# Region, so a resource cannot exist there. An access-denied answer from any other Region
# is reported as "denied by the project's Region policy" and passes. Any other error, or
# any error in the selected Region, means the check did not run: exit 2.
# Errors print only the AWS error code, never the message, which names the account.
#
# Usage: scripts/verify_teardown.sh      uses AWS_PROFILE (default cco)
set -euo pipefail

export AWS_PROFILE="${AWS_PROFILE:-cco}"
SELECTED_REGION="${AWS_REGION:-eu-north-1}"
read -r -a REGIONS <<<"${VERIFY_REGIONS:-eu-north-1 us-east-1}"
DENIED='^(UnauthorizedOperation|AccessDenied|AccessDeniedException)$'
left=0
errors=0

# check <scope> <what> <aws args...>: run a describe call whose --query prints one ID per
# item, and report how many there are. Any error counts as not verified.
check() {
  local scope="$1" what="$2" output count code
  shift 2
  if ! output=$(aws --output text "$@" 2>&1); then
    code=$(grep -oE 'An error occurred \([A-Za-z.]+\)' <<<"$output" | grep -oE '\([A-Za-z.]+\)' | tr -d '()' || true)
    if [[ "$scope" != "$SELECTED_REGION" && "$scope" != "global" && "$code" =~ $DENIED ]]; then
      printf '%-11s %-34s 0 (denied by the project Region policy: %s)\n' "$scope" "$what" "$code"
      return
    fi
    printf '%-11s %-34s ERROR %s\n' "$scope" "$what" "${code:-unknown error, run the call by hand}"
    errors=$((errors + 1))
    return
  fi
  output=$(tr '\t' '\n' <<<"$output" | grep -v -e '^None$' -e '^$' || true)
  count=$(grep -c . <<<"$output" || true)
  if ((count > 0)); then
    printf '%-11s %-34s %s left: %s\n' "$scope" "$what" "$count" "$(tr '\n' ' ' <<<"$output")"
    left=$((left + count))
  else
    printf '%-11s %-34s 0\n' "$scope" "$what"
  fi
}

echo "verify_teardown: $(date -u +%Y-%m-%dT%H:%M:%SZ), profile ${AWS_PROFILE}"
for region in "${REGIONS[@]}"; do
  r=(--region "$region")
  check "$region" "instances (not terminated)" ec2 describe-instances "${r[@]}" \
    --filters "Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped" \
    --query 'Reservations[].Instances[].InstanceId'
  check "$region" "volumes" ec2 describe-volumes "${r[@]}" --query 'Volumes[].VolumeId'
  check "$region" "snapshots owned by the project" ec2 describe-snapshots "${r[@]}" \
    --owner-ids self --query 'Snapshots[].SnapshotId'
  check "$region" "AMIs owned by the project" ec2 describe-images "${r[@]}" \
    --owners self --query 'Images[].ImageId'
  check "$region" "Elastic IPs" ec2 describe-addresses "${r[@]}" --query 'Addresses[].PublicIp'
  check "$region" "NAT gateways" ec2 describe-nat-gateways "${r[@]}" \
    --filter "Name=state,Values=pending,available,failed" --query 'NatGateways[].NatGatewayId'
  check "$region" "load balancers (ALB, NLB, GWLB)" elbv2 describe-load-balancers "${r[@]}" \
    --query 'LoadBalancers[].LoadBalancerName'
  check "$region" "load balancers (Classic)" elb describe-load-balancers "${r[@]}" \
    --query 'LoadBalancerDescriptions[].LoadBalancerName'
  check "$region" "security groups other than default" ec2 describe-security-groups "${r[@]}" \
    --query "SecurityGroups[?GroupName!='default'].GroupId"
done
check "global" "IAM roles named cco*" iam list-roles \
  --query "Roles[?starts_with(RoleName, 'cco')].RoleName"
check "global" "IAM instance profiles named cco*" iam list-instance-profiles \
  --query "InstanceProfiles[?starts_with(InstanceProfileName, 'cco')].InstanceProfileName"

if ((errors > 0)); then
  echo "NOT VERIFIED: ${errors} check(s) failed to run"
  exit 2
fi
if ((left > 0)); then
  echo "LEFT OVER: ${left} resource(s). Run scripts/teardown.sh again or delete them by hand."
  exit 1
fi
echo "CLEAN"
