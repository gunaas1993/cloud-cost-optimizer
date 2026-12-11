#!/usr/bin/env bash
# Redeploy without replacing the instance (design 13): through SSM Run Command (no SSH),
# fetch the newest commit of the deployed branch, then rebuild and restart the containers.
# The database volume and .env stay as they are.
#
# Usage: scripts/deploy/redeploy.sh     reads the instance ID from the Terraform state
# Optional: AWS_PROFILE (default cco), AWS_REGION (default eu-north-1), INSTANCE_ID.
set -euo pipefail

cd "$(dirname "$0")/../.."
export AWS_PROFILE="${AWS_PROFILE:-cco}"
REGION="${AWS_REGION:-eu-north-1}"
INSTANCE_ID="${INSTANCE_ID:-$(terraform -chdir=infra/terraform output -raw instance_id)}"
TIMEOUT_SECONDS="${TIMEOUT_SECONDS:-900}"

ssm() { aws ssm --region "$REGION" --output text "$@"; }

# These run on the instance under sh (AWS-RunShellScript), so $(...) must not expand here.
# shellcheck disable=SC2016
commands='["set -eu","cd /opt/cco","branch=$(git rev-parse --abbrev-ref HEAD)","git fetch --depth 1 origin \"$branch\"","git reset --hard FETCH_HEAD","git log -1 --oneline","docker compose up -d --build","docker compose ps"]'
command_id=$(ssm send-command --instance-ids "$INSTANCE_ID" --document-name AWS-RunShellScript \
  --comment "CCO redeploy" --timeout-seconds "$TIMEOUT_SECONDS" \
  --parameters "{\"commands\":${commands},\"executionTimeout\":[\"${TIMEOUT_SECONDS}\"]}" \
  --query Command.CommandId)
echo "redeploy: command ${command_id} sent to ${INSTANCE_ID}"

deadline=$((SECONDS + TIMEOUT_SECONDS + 60))
while :; do
  status=$(ssm get-command-invocation --command-id "$command_id" --instance-id "$INSTANCE_ID" \
    --query Status 2>/dev/null || echo Pending)
  case "$status" in
    Pending | InProgress | Delayed) ;;
    *) break ;;
  esac
  if ((SECONDS >= deadline)); then
    echo "redeploy: still ${status} after ${TIMEOUT_SECONDS}s" >&2
    exit 1
  fi
  sleep 10
done

ssm get-command-invocation --command-id "$command_id" --instance-id "$INSTANCE_ID" \
  --query '[StandardOutputContent,StandardErrorContent]'
echo "redeploy: ${status}"
[[ "$status" == "Success" ]]
